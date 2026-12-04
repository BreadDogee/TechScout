import asyncio
import os
from pathlib import Path
from uuid import uuid4

import asyncpg

from techscout.adapters.postgres import PostgresRepository
from techscout.config import get_settings


async def main():
    if os.environ.get("TECHSCOUT_LOAD_DEMO", "true").lower() != "true":
        return
    pool = await asyncpg.create_pool(get_settings().database_url.get_secret_value())
    try:
        repository = PostgresRepository(pool)
        if not await repository.candidates():
            ident = str(uuid4())
            csv = Path("seeds/demo-catalog.csv").read_text(encoding="utf-8")
            await repository.create_import(ident, "catalog", csv, "demo-catalog.csv", "seed")
            report = await repository.process_import(ident)
            if not report.accepted_count:
                raise RuntimeError("Seed catalogue contains no accepted rows")
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
