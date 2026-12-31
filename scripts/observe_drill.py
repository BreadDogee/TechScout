"""Run against a new disposable cluster, outside the project and its .env file."""

import csv
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
PROFILE = {"budget_rub": 30000, "confirmed": True}


def ports():
    result = set()
    while len(result) < 3:
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            result.add(sock.getsockname()[1])
    return result


def wait_for(predicate, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if predicate():
                return
        except httpx.TransportError:
            pass
        time.sleep(0.5)
    raise TimeoutError("Local exercise did not reach the expected state")


def catalog():
    with (ROOT / "seeds/demo-catalog.csv").open(encoding="utf-8-sig") as source:
        sample = next(csv.DictReader(source))
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(sample))
    writer.writeheader()
    for i in range(30):
        writer.writerow(dict(sample, model_id=str(uuid4()), offer_id=str(uuid4()), name=f"Demo {i}",
                             sku=f"EX-{i}", price_rub=15000 + i * 500))
    return out.getvalue().encode()


def run(work, stack):
    pg_port, api_port, monitor_port = ports()
    target = f"http://{HOST}:{api_port}"
    monitor = f"http://{HOST}:{monitor_port}"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TECHSCOUT_", "PG", "K6_"))}
    password = secrets.token_hex(24)
    env.update(
        TECHSCOUT_DATABASE_URL=f"postgresql://owner:{password}@{HOST}:{pg_port}/postgres",
        TECHSCOUT_BACKEND="postgres", TECHSCOUT_ENVIRONMENT="production", TECHSCOUT_LOG_LEVEL="warning",
        TECHSCOUT_JWT_SECRET=secrets.token_hex(32), TECHSCOUT_ADMIN_PASSWORD=secrets.token_hex(20),
        RUNTIME_DB_PASSWORD=secrets.token_hex(24), BASE_URL=target, NO_PROXY=HOST,
        PYTHONPATH=os.pathsep.join((str(ROOT / "src"), env.get("PYTHONPATH", ""))),
    )
    db = work / "db"
    pwfile = work / "password"
    pwfile.write_text(password, encoding="ascii")
    log = stack.enter_context((work / "exercise.log").open("w+b"))

    def command(*args):
        subprocess.run(args, check=True, cwd=work, env=env, stdout=log, stderr=log)

    def launch(*args):
        proc = subprocess.Popen(args, cwd=work, env=env, stdout=log, stderr=log)

        def cleanup():
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=15)
        stack.callback(cleanup)

    def start_pg():
        launch("postgres", "-D", db, "-h", HOST, "-p", str(pg_port), "-k", "")
        import asyncio
        import asyncpg

        async def can_connect():
            try:
                conn = await asyncpg.connect(env["TECHSCOUT_DATABASE_URL"], timeout=2)
                await conn.close()
                return True
            except (OSError, asyncpg.CannotConnectNowError):
                return False

        wait_for(lambda: asyncio.run(can_connect()))

    command("initdb", "-U", "owner", "-E", "UTF8", "-D", db, "--no-locale",
            "-A", "scram-sha-256", "--pwfile", pwfile)
    pwfile.unlink()
    start_pg()
    (work / "alembic.ini").write_text(
        f"[alembic]\nscript_location = {(ROOT / 'migrations').as_posix()}\n", encoding="utf-8")
    command(sys.executable, "-m", "alembic", "upgrade", "head")
    command(sys.executable, "-m", "techscout.runtime_role")
    env["TECHSCOUT_DATABASE_URL"] = (
        f"postgresql://techscout_runtime:{env.pop('RUNTIME_DB_PASSWORD')}@{HOST}:{pg_port}/postgres"
    )
    launch(sys.executable, "-m", "uvicorn", "techscout.app:create_app", "--factory",
           "--host", HOST, "--port", str(api_port), "--no-access-log")
    client = stack.enter_context(httpx.Client(base_url=target, trust_env=False, timeout=5))
    wait_for(lambda: client.get("/ready").status_code == 200)
    token = client.post("/v1/auth/token", json={"email": "admin@example.test",
                        "password": env["TECHSCOUT_ADMIN_PASSWORD"]}).raise_for_status().json()["access_token"]
    report = client.post("/v1/imports", headers={"Authorization": "Bearer " + token},
                         files={"file": ("trial.csv", catalog())}).raise_for_status().json()
    assert report["accepted_count"] == 30, report["rows"][:1]
    previous = client.post("/v1/selections", json=PROFILE).raise_for_status().json()
    assert previous["status"] == "found"
    previous_url = "/v1/selections/" + previous["id"]
    saved = client.get(previous_url).raise_for_status().json()
    config = {
        "global": {"scrape_interval": "2s", "scrape_timeout": "1500ms"},
        "rule_files": [(ROOT / "monitoring/alerts.yml").as_posix()],
        "scrape_configs": [{"job_name": "techscout", "static_configs": [{"targets": [f"{HOST}:{api_port}"]}]}],
    }
    (work / "prom.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    launch("prometheus", "--config.file=prom.yml", f"--web.listen-address={HOST}:{monitor_port}",
           "--storage.tsdb.path=metrics")
    wait_for(lambda: client.get(monitor + "/-/ready").is_success)
    command("k6", "run", "--quiet", "--no-usage-report", "--summary-export=result.json",
            ROOT / "tests/load/smoke.js")
    metrics = json.loads((work / "result.json").read_text())["metrics"]
    assert metrics["checks"]["fails"] == 0 and metrics["http_reqs"]["count"] >= 150
    results = {"requests": metrics["http_reqs"]["count"], "p95_ms": metrics["http_req_duration"]["p(95)"],
               "failed": metrics["checks"]["fails"], "models": report["accepted_count"]}
    query = ('sum(increase(techscout_http_duration_seconds_count'
             '{method="POST",route="/v1/selections",outcome="success"}[1m]))')
    data = client.get(monitor + "/api/v1/query", params={"query": query}).raise_for_status().json()
    assert float(data["data"]["result"][0]["value"][1]) > 0

    def storage_alarm():
        alerts = client.get(monitor + "/api/v1/alerts").raise_for_status().json()["data"]["alerts"]
        return any(a["labels"]["alertname"] == "TechScoutStorageUnavailable" and
                   a["state"] == "firing" for a in alerts)

    start = time.monotonic()

    def mark(step):
        results[step] = {"utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                         "seconds": round(time.monotonic() - start, 3)}

    mark("stop")
    command("pg_ctl", "-D", db, "-m", "fast", "-w", "stop")
    assert client.get("/health").status_code == 200 and client.get("/ready").status_code == 503
    mark("unavailable")
    results["failed_probes"] = 0
    while not storage_alarm():
        assert time.monotonic() - start < 55, "No alarm"
        response = client.post("/v1/selections", json=PROFILE)
        assert 500 <= response.status_code < 600
        results["failed_probes"] += 1
        time.sleep(1)
    mark("firing")
    start_pg()
    wait_for(lambda: client.get("/ready").status_code == 200)
    assert client.get(previous_url).raise_for_status().json() == saved
    assert client.post("/v1/selections", json=PROFILE).raise_for_status().json()["status"] == "found"
    mark("recovered")
    wait_for(lambda: not storage_alarm())
    mark("resolved")
    command("pg_ctl", "-D", db, "-m", "fast", "-w", "stop")
    return results


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, ExitStack() as resources:
        print(json.dumps(run(Path(folder), resources), indent=2))
