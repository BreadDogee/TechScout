import json


class Broker:
    def __init__(self,url):
        self.url = url
        self.connection = None

    async def publish(self, import_id):
        import aio_pika
        if self.connection is None or self.connection.is_closed:
            self.connection = await aio_pika.connect_robust(self.url,timeout=3)
        async with self.connection.channel(publisher_confirms=True) as channel:
            await channel.declare_queue('techscout.imports.dlq',durable=True)
            await channel.declare_queue('techscout.imports',durable=True,arguments={'x-dead-letter-exchange':'','x-dead-letter-routing-key':'techscout.imports.dlq'})
            await channel.default_exchange.publish(aio_pika.Message(body=json.dumps({'import_id':import_id}).encode(),message_id=import_id,delivery_mode=aio_pika.DeliveryMode.PERSISTENT),routing_key='techscout.imports',mandatory=True)

    async def close(self):
        if self.connection and not self.connection.is_closed:
            await self.connection.close()
