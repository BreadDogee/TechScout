"""Recheck the active catalog without recreating models, offers or selections."""
import asyncio
from collections import defaultdict
from datetime import date, timedelta

import asyncpg

from techscout.adapters.postgres import PostgresRepository
from techscout.adapters.support_registry import POLICY_FIELDS, SupportRegistry
from techscout.adapters.web_search import WebSearch
from techscout.config import get_settings
from techscout.services.catalog_research import regional_policy
from techscout.services.live_check import LiveCheck, PRICE_REFERENCES, price_search_variants


async def refresh(repo, web, today):
    support = SupportRegistry()
    checker = LiveCheck(web, "", "", repository=repo)
    rows = [row for row in await repo.candidates() if row.is_active]
    by_name = defaultdict(list)
    registry = {}
    originals = {row.offer_id: row for row in rows}
    for row in await support.apply(rows):
        by_name[row.name].append(row)
        if row is not originals[row.offer_id] and row.specs.support_policy_url in support.registry_urls:
            registry[row.model_id] = row
    print(f"Checking {len(rows)} configurations, {len(by_name)} models", flush=True)
    checks = await repo.price_checks()
    await checker.refresh_known_prices(today)
    cutoff = today - timedelta(days=1)
    slots = asyncio.Semaphore(3)

    async def refresh_model(name, offers):
        async with slots:
            to_price = [
                row for row in offers
                if row.region in {"cn", "global"} and row.ram_gb and row.price_reference not in PRICE_REFERENCES
                and not checks.get(row.offer_id, ((), None))[0]
                and await repo.claim_price_check(row, today, cutoff)
            ]
            variants = tuple(price_search_variants(to_price))
            urls = tuple(dict.fromkeys(row.source_url for row in offers if row.source_url))
            try:
                evidence = await checker.evidence(name, urls, ("OS upgrades security updates 软件维护 系统升级 安全更新",), variants)
            except TimeoutError:
                evidence = []
            updated = 0
            for row in to_price:
                if await checker.save_price(row, evidence, today):
                    updated += 1
            verified = 0
            for row in {row.model_id: row for row in offers}.values():
                fields = regional_policy(evidence, row.region)
                end = None
                if row.model_id in registry:
                    verified_row = registry[row.model_id]
                    fields.update(verified_row.specs.model_dump(include=POLICY_FIELDS, exclude_none=True))
                    end = verified_row.updates_until
                if fields and await repo.save_verified_policy(row.model_id, row.name, row.region, fields, end, today):
                    verified += 1
            print(f"{name}: {len(offers)} configurations; {len(evidence)} sources; "
                  f"{verified} verified policies; {updated} new prices", flush=True)

    await asyncio.gather(*(refresh_model(name, offers) for name, offers in by_name.items()))
    rows = [row for row in await repo.candidates() if row.is_active]
    editions = {(row.name, row.region): row for row in rows}
    print(f"Complete: {len(editions)} editions; "
          f"{sum(bool(row.updates_until or row.specs.security_update_years) for row in editions.values())} with security policy; "
          f"{sum(row.price_reference in PRICE_REFERENCES for row in rows)}/{len(rows)} priced configurations", flush=True)


async def main():
    settings = get_settings()
    web = WebSearch(settings.ollama_web_key.get_secret_value(), browser_url=settings.browser_search_url,
                    brave_key=settings.brave_search_key.get_secret_value(),
                    tavily_key=settings.tavily_search_key.get_secret_value())
    pool = await asyncpg.create_pool(settings.database_url.get_secret_value(), min_size=1, max_size=6, command_timeout=5)
    try:
        await refresh(PostgresRepository(pool), web, date.today())
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
