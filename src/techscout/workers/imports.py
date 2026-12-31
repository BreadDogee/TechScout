import asyncio
import json
import random
import signal
from uuid import UUID

import aio_pika
import asyncpg
import structlog

from techscout.adapters.broker import declare_import_topology, send_to_dlq
from techscout.adapters.postgres import PostgresRepository
from techscout.config import get_settings
from techscout.logging import configure_logging

logger = structlog.get_logger(component="import_worker")


def is_transient(error: Exception) -> bool:
    # PostgreSQL connection errors, transaction rollbacks, resource shortage and restart.
    state = getattr(error, "sqlstate", None) or ""
    return (
        isinstance(error, OSError)
        or state.startswith(("08", "40", "53"))
        or state in {"55P03", "57014", "57P01", "57P02", "57P03"}
    )


async def process_with_retry(repo, ident, *, max_attempts=3, on_failure=None):
    for attempt in range(1, max_attempts + 1):
        try:
            report = await repo.process_import(ident)
        except Exception as error:
            transient = is_transient(error)
            error_type = type(error).__name__
            if transient and attempt < max_attempts:
                delay = random.uniform(0, 2 ** (attempt - 1))
                logger.warning(
                    "import_retry",
                    import_id=ident,
                    attempt=attempt,
                    error_type=error_type,
                    delay_seconds=delay,
                )
                await asyncio.sleep(delay)
                continue

            # The import transaction rolled back. A second worker could already have succeeded.
            if not await repo.mark_import_failed(ident):
                current = await repo.report(ident)
                if current is not None and current.status == "completed":
                    return True
            reason = "Temporary failure, retry limit reached" if transient else "Permanent import failure"
            reason = f"{reason}: {error_type}"
        else:
            if report is None:
                # A stale broker notification is diagnosable, but a vanished pending row
                # needs no further processing by the periodic scanner.
                if on_failure is None:
                    return True
                error_type, reason = "UnknownImport", "No committed import with this identifier"
            elif report.status == "failed":
                # A recovery scan can fail a job before its broker notification arrives.
                error_type, reason = "ImportAlreadyFailed", "Import already failed, check worker logs"
            else:
                return True

        logger.error("import_failed", import_id=ident, attempts=attempt, error_type=error_type)
        if on_failure is not None:
            await on_failure(attempt, error_type, reason)
        return False


async def handle_message(repo, channel, message, *, max_attempts=3):
    async def dead_letter(attempts, kind, reason):
        await send_to_dlq(channel, message, attempts, kind, reason)

    try:
        try:
            value = json.loads(message.body)["import_id"]
            if not isinstance(value, str):
                raise ValueError
            ident = str(UUID(value))
        except (ValueError, TypeError, KeyError, RecursionError):
            await dead_letter(1, "InvalidMessage", "Expected JSON with a UUID import_id")
        else:
            await process_with_retry(repo, ident, max_attempts=max_attempts, on_failure=dead_letter)
    except Exception as error:
        # Cannot persist the terminal status or confirm the DLQ copy. Retain the original.
        logger.warning("import_delivery_unconfirmed", error_type=type(error).__name__)
        await asyncio.sleep(random.uniform(0.5, 1))
        await message.nack(requeue=True)
        return
    await message.ack()


async def recover_once(repo, stop, *, max_attempts=3):
    for ident in await repo.pending():
        if stop.is_set():
            break
        await process_with_retry(repo, ident, max_attempts=max_attempts)


async def wait_or_stop(stop):
    try:
        await asyncio.wait_for(stop.wait(), timeout=5)
    except TimeoutError:
        pass


async def recover(repo, stop, max_attempts):
    while not stop.is_set():
        try:
            await recover_once(repo, stop, max_attempts=max_attempts)
        except Exception as error:
            logger.warning("pending_scan_failed", error_type=type(error).__name__)
        await wait_or_stop(stop)


async def consume(repo, stop, url, max_attempts):
    while not stop.is_set():
        try:
            async with await aio_pika.connect_robust(url, timeout=3) as connection:
                channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
                await channel.set_qos(prefetch_count=1)
                _, queue = await declare_import_topology(channel)

                # Cancel delivery first, then wait for the in-flight commit and ACK before
                # closing the channel. A hard kill still leaves an unacknowledged delivery.
                async with asyncio.TaskGroup() as processing:

                    async def handler(message):
                        processing.create_task(
                            handle_message(repo, channel, message, max_attempts=max_attempts)
                        )

                    tag = await queue.consume(handler)
                    await stop.wait()
                    await queue.cancel(tag)
        except Exception as error:
            logger.warning("broker_unavailable", error_type=type(error).__name__)
            await wait_or_stop(stop)


async def main():
    settings = get_settings()
    configure_logging(settings.log_level)
    pool = await asyncpg.create_pool(
        settings.database_url.get_secret_value(), command_timeout=5, min_size=1, max_size=5
    )
    repo = PostgresRepository(pool)
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    try:
        await asyncio.gather(
            recover(repo, stop, settings.import_max_attempts),
            consume(repo, stop, settings.broker_url.get_secret_value(), settings.import_max_attempts),
        )
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
