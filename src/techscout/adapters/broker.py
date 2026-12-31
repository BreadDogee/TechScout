import asyncio
import json
from datetime import UTC, datetime

import aio_pika

IMPORT_QUEUE = "techscout.imports"
DEAD_QUEUE = "techscout.imports.dlq"
EVENT_EXCHANGE = "techscout.events"
IMPORT_ROUTING_KEY = "import.uploaded"


async def declare_import_topology(channel):
    events = await channel.declare_exchange(EVENT_EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
    await channel.declare_queue(DEAD_QUEUE, durable=True)
    # Keep the original queue arguments so existing volumes upgrade without PRECONDITION_FAILED.
    queue = await channel.declare_queue(
        IMPORT_QUEUE,
        durable=True,
        arguments={"x-dead-letter-exchange": "", "x-dead-letter-routing-key": DEAD_QUEUE},
    )
    await queue.bind(events, routing_key=IMPORT_ROUTING_KEY)
    return events, queue


async def send_to_dlq(channel, original, attempts: int, kind: str, reason: str):
    """Publish before acknowledging. Never put raw SQL, credentials or CSV fields in headers."""
    message = aio_pika.Message(
        original.body,
        content_type=original.content_type,
        message_id=original.message_id,
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        headers={
            "x-original-routing-key": original.routing_key,
            "x-attempts": attempts,
            "x-failure-kind": kind,
            "x-failure-reason": reason[:500],
            "x-failed-at": datetime.now(UTC).isoformat(),
        },
    )
    await channel.default_exchange.publish(message, routing_key=DEAD_QUEUE, mandatory=True, timeout=3)


class Broker:
    def __init__(self, url):
        self.url = url
        self.connection = None
        self._connect_lock = asyncio.Lock()

    async def _connection(self):
        async with self._connect_lock:
            if self.connection is None or self.connection.is_closed:
                self.connection = await aio_pika.connect_robust(self.url, timeout=3)
            return self.connection

    async def publish(self, import_id):
        # A reconnecting broker must not block the 202 after the job was committed.
        async with asyncio.timeout(4):
            connection = await self._connection()
            async with connection.channel(publisher_confirms=True, on_return_raises=True) as channel:
                events, _ = await declare_import_topology(channel)
                message = aio_pika.Message(
                    body=json.dumps({"import_id": import_id}).encode(),
                    content_type="application/json",
                    message_id=import_id,
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                )
                await events.publish(message, routing_key=IMPORT_ROUTING_KEY, mandatory=True)

    async def probe(self) -> dict[str, int]:
        connection = await self._connection()
        async with connection.channel(publisher_confirms=False) as channel:
            result = {}
            for label, queue_name in (("imports", IMPORT_QUEUE), ("dlq", DEAD_QUEUE)):
                queue = await channel.declare_queue(queue_name, passive=True, robust=False)
                result[label] = queue.declaration_result.message_count
            return result

    async def close(self):
        if self.connection and not self.connection.is_closed:
            await self.connection.close()
