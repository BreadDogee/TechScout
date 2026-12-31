"""Small, bounded collectors. Only route templates and finite labels enter Prometheus."""

import asyncio

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.25, 0.3, 0.5, 1, 2.5, 5, 10, 30, 60)
METHODS = {"GET", "POST", "HEAD", "OPTIONS", "PUT", "PATCH", "DELETE"}


class Metrics:
    def __init__(self, version):
        registry = self.registry = CollectorRegistry()
        self.requests = Counter("techscout_http_requests_total", "HTTP requests",
                                ["method", "route", "status"], registry=registry)
        self.duration = Histogram("techscout_http_duration_seconds", "HTTP response latency",
                                  ["method", "route", "outcome"], buckets=BUCKETS, registry=registry)
        self.selections = Counter("techscout_selections_total", "New selections",
                                  ["result"], registry=registry)
        self.denied = Counter("techscout_rejections_total", "Rejected operations",
                              ["reason"], registry=registry)
        self.dependency = Gauge("techscout_dependency_up", "Last bounded dependency probe",
                                ["dependency"], registry=registry)
        self.pool_used = Gauge("techscout_pool_in_use", "Checked out connections", registry=registry)
        self.pool_max = Gauge("techscout_pool_capacity", "Pool capacity", registry=registry)
        self.queue = Gauge("techscout_queue_messages", "Ready messages", ["queue"], registry=registry)
        self.age = Gauge("techscout_pending_oldest_seconds", "Oldest pending job", registry=registry)
        self.imports = Gauge("techscout_imports_30d", "Matured jobs in a rolling window",
                             ["result"], registry=registry)
        Gauge("techscout_build_info", "API version", ["version"], registry=registry).labels(version).set(1)

    def observe(self, method, route, status, elapsed):
        method = method if method in METHODS else "OTHER"
        outcome = "server_error" if status >= 500 else ("client_error" if status >= 400 else "success")
        self.requests.labels(method, route, str(status)).inc()
        self.duration.labels(method, route, outcome).observe(elapsed)
        reason = {401: "unauthenticated", 403: "forbidden", 409: "conflict", 413: "size",
                  422: "validation", 429: "rate_limit"}.get(status)
        if reason:
            self.denied.labels(reason).inc()

    async def refresh(self, state):
        details = await check_dependencies(state)
        pool = state.pool
        if pool is None:
            return
        self.pool_used.set(pool.get_size() - pool.get_idle_size())
        self.pool_max.set(pool.get_max_size())
        try:
            if details["status"] == "unavailable":
                raise ConnectionError
            row = await asyncio.wait_for(state.repository.import_stats(), state.settings.probe_timeout)
            self.age.set(row["oldest"])
            for result in ("timely", "missed"):
                self.imports.labels(result).set(row[result])
        except Exception:
            # A missing measurement must not turn into a healthy zero on the panel.
            self.age.set(float("nan"))
            for result in ("timely", "missed"):
                self.imports.labels(result).set(float("nan"))


async def check_dependencies(state):
    metrics = state.metrics

    async def check(name, probe):
        if probe is None:
            return "disabled"
        try:
            result = await asyncio.wait_for(probe(), state.settings.probe_timeout)
            ok = result is not False and result is not None
        except Exception:
            ok, result = False, None
        if name == "broker":
            for queue in ("imports", "dlq"):
                metrics.queue.labels(queue).set(result[queue] if ok else float("nan"))
        metrics.dependency.labels(name).set(int(ok))
        return "ok" if ok else "down"

    probes = {
        "database": state.repository.ready,
        "cache": state.cache.ping if state.cache is not None else None,
        "broker": state.broker.probe if state.broker is not None else None,
    }
    results = await asyncio.gather(*(check(name, probe) for name, probe in probes.items()))
    checks = dict(zip(probes, results))
    status = "degraded" if "down" in results else "ok"
    if checks["database"] == "down":
        status = "unavailable"
    return {"status": status, "backend": state.settings.backend, "checks": checks}
