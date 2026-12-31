"""Bootstrap least-privilege access in the dedicated Compose database after Alembic."""

import asyncio
import os

import asyncpg

from techscout.config import get_settings


async def grant_access(conn):
    await conn.execute("""
        REVOKE CREATE ON SCHEMA public FROM PUBLIC, techscout_runtime;
        GRANT USAGE ON SCHEMA public TO techscout_runtime;
        GRANT SELECT, INSERT ON admins, import_rows, selections, selection_items, selection_keys
            TO techscout_runtime;
        GRANT SELECT, INSERT, UPDATE ON imports, phone_models, modifications, characteristics,
            offers, stores, request_quotas TO techscout_runtime;
        REVOKE ALL ON audit_events FROM techscout_runtime;
        GRANT INSERT ON audit_events TO techscout_runtime;
    """)


async def main():
    password = os.environ["RUNTIME_DB_PASSWORD"]
    if not password:
        raise ValueError("Runtime password is required")
    conn = await asyncpg.connect(get_settings().database_url.get_secret_value())
    try:
        async with conn.transaction():
            role = await conn.fetchrow("""
                SELECT rolsuper, rolcreatedb, rolcreaterole, rolcanlogin
                FROM pg_roles WHERE rolname='techscout_runtime'
            """)
            if not role:
                statement = await conn.fetchval(
                    "SELECT format('CREATE ROLE techscout_runtime LOGIN PASSWORD %L', $1::text)", password
                )
                await conn.execute(statement)
            elif role["rolsuper"] or role["rolcreatedb"] or role["rolcreaterole"] or not role["rolcanlogin"]:
                raise RuntimeError("Use an unprivileged runtime login in a dedicated database")
            await grant_access(conn)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
