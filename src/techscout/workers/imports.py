import asyncio
import json
import random
import signal
from uuid import UUID

import asyncpg
import aio_pika
import structlog

from techscout.adapters.postgres import PostgresRepository
from techscout.config import get_settings
from techscout.logging import configure_logging


async def process_with_retry(repo, ident):
    for attempt in range(3):
        try:
            await repo.process_import(ident)
            return True
        except Exception:
            if attempt < 2:
                await asyncio.sleep(random.uniform(0,2**attempt))
    return False


async def main():
    s=get_settings()
    configure_logging(s.log_level)
    logger = structlog.get_logger(component="import_worker")
    pool=await asyncpg.create_pool(s.database_url.get_secret_value(),command_timeout=5,min_size=1,max_size=5)
    repo=PostgresRepository(pool)
    stop=asyncio.Event()
    for sig in (signal.SIGTERM,signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig,stop.set)

    async def recover():
        # Durable job is authoritative. Duplicate wakeups are safe via row lock and status.
        while not stop.is_set():
            try:
                for ident in await repo.pending():
                    if stop.is_set():
                        break
                    await process_with_retry(repo,ident)
            except Exception as error:
                logger.warning("pending_scan_failed", error_type=type(error).__name__)
            try:
                await asyncio.wait_for(stop.wait(),timeout=5)
            except TimeoutError:
                pass

    async def consume():
        while not stop.is_set():
            try:
                async with await aio_pika.connect_robust(s.broker_url.get_secret_value(),timeout=3) as connection:
                    channel=await connection.channel()
                    await channel.set_qos(prefetch_count=1)
                    await channel.declare_queue('techscout.imports.dlq',durable=True)
                    queue=await channel.declare_queue('techscout.imports',durable=True,arguments={'x-dead-letter-exchange':'','x-dead-letter-routing-key':'techscout.imports.dlq'})
                    async def handler(message):
                        try:
                            ident=str(UUID(json.loads(message.body)['import_id']))
                        except (ValueError,TypeError,KeyError):
                            await message.reject(requeue=False)
                            return
                        if await process_with_retry(repo,ident):
                            await message.ack()
                        else:
                            await message.reject(requeue=False)
                    tag=await queue.consume(handler)
                    await stop.wait()
                    await queue.cancel(tag)
            except Exception as error:
                logger.warning("broker_unavailable", error_type=type(error).__name__)
                try:
                    await asyncio.wait_for(stop.wait(), timeout=5)
                except TimeoutError:
                    pass
    try:
        await asyncio.gather(recover(),consume())
    finally:
        await pool.close()


if __name__ == '__main__':
    asyncio.run(main())
