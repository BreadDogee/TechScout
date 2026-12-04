"""Load synthetic catalog once, explicitly enabled for a local teaching stand."""
import asyncio
import csv
import os
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
import asyncpg
from techscout.adapters.postgres import PostgresRepository
from techscout.config import get_settings
from techscout.services.imports import validate_file
from techscout.services.market_prices import apply_ozon_prices


def seed_price_sources(content, observations):
    rows = {row["sku"]: row for row in csv.DictReader(content.splitlines())}
    sources = {}
    for item in csv.DictReader(observations.splitlines()):
        row = rows.get(item["sku"])
        if (row and row["price_reference"] in {"ozon", "ozon_listing"}
                and row["price_checked_on"] == item["observed_on"]):
            sources.setdefault(row["offer_id"], []).append(item["listing_id"])
    return sources


async def apply_verified_evidence(repo, content):
    rows = {row["sku"]: row for row in csv.DictReader(content.splitlines())}
    sources = {}
    observations = {}
    with Path("seeds/ozon-known-listings.csv").open(encoding="utf-8") as file:
        for item in csv.DictReader(file):
            if item["sku"] in rows and item["listing_id"].isascii() and item["listing_id"].isdigit():
                sources.setdefault(rows[item["sku"]]["offer_id"], []).append(item["listing_id"])
                if item["price_rub"] and item["observed_on"]:
                    observations[item["sku"]] = Decimal(item["price_rub"]), date.fromisoformat(item["observed_on"])
    for row in await repo.candidates():
        if row.sku not in observations or not row.is_active or row.price_reference != "unverified":
            continue
        amount, observed_on = observations[row.sku]
        if not amount.is_finite() or amount <= 0 or observed_on > date.today() + timedelta(days=1):
            continue
        priced = row.model_copy(update={"price_rub": amount, "price_checked_on": observed_on,
                                       "price_reference": "ozon_listing", "is_demo": False, "in_stock": True})
        await repo.save_market_price(priced, sources[rows[row.sku]["offer_id"]], historical=True)
    await repo.remember_price_sources(sources)
    editions = {(row["name"], row["region"]): row for row in rows.values()}
    with Path("seeds/catalog-support-verified.csv").open(encoding="utf-8") as file:
        for fact in csv.DictReader(file):
            row = editions.get((fact["model"], fact["region"]))
            if not row:
                continue
            fields = {"support_policy_url": fact["support_policy_url"]}
            fields.update({key: int(fact[key]) for key in ("os_update_generations", "security_update_years") if fact[key]})
            end = date.fromisoformat(fact["updates_until"]) if fact["updates_until"] else None
            await repo.save_verified_policy(row["model_id"], row["name"], row["region"], fields, end, date(2026, 12, 2))


async def apply_scenario_evidence(repo, content, actor):
    extras = []
    for filename, seed_id in (
        ("flip-catalog.csv", "techscout-flip-catalog-v1"),
        ("catalog-additions.csv", "techscout-catalog-additions-v1"),
    ):
        extra = validate_file((Path("seeds") / filename).read_bytes())
        ident = str(uuid5(NAMESPACE_URL, seed_id))
        if not await repo.report(ident):
            await repo.create_import(ident, "catalog", extra, filename, actor)
        if (await repo.process_import(ident)).rejected_count:
            raise RuntimeError(f"Invalid rows in {filename}")
        extras.append(extra)
    await apply_verified_evidence(repo, extras[0])

    facts = []
    model_ids = {}
    images = {}
    for data in (content, *extras):
        for row in csv.DictReader(data.splitlines()):
            model_id = row["model_id"]
            checked_on = date.fromisoformat(row["checked_on"])
            model_ids[row["name"], row["region"]] = model_id
            if url := row.get("image_url"):
                images.setdefault(model_id, (model_id, "image_url", url, url, checked_on))
            if row.get("active_cooling"):
                for field in ("active_cooling", "active_cooling_source_url"):
                    facts.append((model_id, field, row[field], row["active_cooling_source_url"], checked_on))
    with Path("seeds/catalog-scenarios.csv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if model_id := model_ids.get((row.pop("model"), row.pop("region"))):
                for code, value in row.items():
                    if value and value.strip():
                        facts.append((model_id, code, value, value if code.endswith("_url") else None, date(2026, 12, 3)))
    with Path("seeds/catalog-charging-verified.csv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if model_id := model_ids.get((row["model"], row["region"])):
                for code in ("wireless_charging", "wireless_watts"):
                    facts.append((model_id, code, row[code], row["source_url"], date(2026, 12, 4)))
    with Path("seeds/catalog-filter-facts.csv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if model_id := model_ids.get((row["model"], row["region"])):
                code, url = row["field"], row["source_url"]
                facts.append((model_id, code, row["value"], url, date(2026, 12, 4)))
                if code in {"front_camera_details", "telephoto_details", "pwm_note"}:
                    prefix = code.removesuffix("_details").removesuffix("_note")
                    facts.append((model_id, f"{prefix}_source_url", url, url, date(2026, 12, 4)))
    await repo.backfill_catalog_facts(list(dict.fromkeys([*facts, *images.values()])))


async def main():
    if os.environ.get("TECHSCOUT_LOAD_DEMO", "false").lower() != "true":
        print("Demo seed disabled")
        return
    settings = get_settings()
    if settings.environment == "production":
        raise RuntimeError("Refusing demo seed in production")
    pool = await asyncpg.create_pool(settings.database_url.get_secret_value(), min_size=1, max_size=2, command_timeout=5)
    try:
        repo = PostgresRepository(pool)
        catalog = os.environ.get("TECHSCOUT_DEMO_CATALOG", "nanoreview")
        filename, seed_id = {
            "nanoreview": ("nanoreview-catalog.csv", "techscout-nanoreview-catalog-v17"),
            "synthetic": ("demo-catalog.csv", "techscout-demo-catalog-v1"),
        }[catalog]
        content = validate_file((Path("seeds") / filename).read_bytes())
        previous = [uuid5(NAMESPACE_URL, f"techscout-nanoreview-catalog-v{version}") for version in range(1, 17)]
        upgrading = catalog == "nanoreview" and await pool.fetchval(
            "SELECT EXISTS (SELECT 1 FROM imports WHERE id=ANY($1::uuid[]) AND status='completed')", previous,
        )
        if catalog == "nanoreview":
            observations = Path("seeds/ozon-price-observations.csv").read_text(encoding="utf-8")
            content = apply_ozon_prices(content, observations)
        expected = sum(1 for _ in csv.DictReader(content.splitlines()))
        ident = str(uuid5(NAMESPACE_URL, seed_id))
        report = await repo.report(ident)
        if report is None:
            if not upgrading and await pool.fetchval("SELECT EXISTS (SELECT 1 FROM phone_models)"):
                print("Existing catalog; demo seed skipped")
                return
            await repo.create_import(ident, "catalog", content, filename, settings.admin_email)
        report = await repo.process_import(ident)
        if report.rejected_count or report.accepted_count != expected:
            raise RuntimeError(f"Expected {expected} valid rows in {filename}")
        if catalog == "nanoreview":
            await repo.remember_price_sources(seed_price_sources(content, observations))
            await apply_verified_evidence(repo, content)
            await apply_scenario_evidence(repo, content, settings.admin_email)
        if upgrading:
            # Keep historical selections readable while retiring the old seeded prices.
            await pool.execute(
                "UPDATE phone_models SET is_active=false WHERE import_id=ANY($1::uuid[]) AND is_active", previous,
            )
        print(f"Demo catalog: {report.accepted_count} rows from {filename}")
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
