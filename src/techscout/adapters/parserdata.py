import asyncio
from decimal import Decimal, InvalidOperation

import httpx
import structlog


DOMAINS = ("ozon.ru", "wildberries.ru", "market.yandex.ru")
log = structlog.get_logger()


def positive_price(value):
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return int(amount) if amount.is_finite() and amount == amount.to_integral_value() and 0 < amount < 1_000_000 else None


class ParserData:
    def __init__(self, token):
        self.token = token

    def client(self):
        return httpx.AsyncClient(base_url="https://apimarket.parserdata.ru/api/v2/",
                                 headers={"Authorization": f"Token {self.token}"}, timeout=8)

    async def job(self, client, endpoint, payload):
        response = await client.post(f"{endpoint}/", json=payload)
        response.raise_for_status()
        task = int(response.json()["task_id"])
        while True:
            response = await client.get(f"{endpoint}/{task}")
            response.raise_for_status()
            body = response.json()
            if body.get("status") != "PARSING":
                return body.get("results", [])
            await asyncio.sleep(3)

    async def prices(self, products, select_links):
        try:
            async with asyncio.timeout(180), self.client() as client:
                cards = await self.job(client, "cards", {"products": products, "domain": DOMAINS})
                links = select_links(cards)
                if links:
                    return await self.job(client, "offers", {"products": [{"link": url} for url in links]})
        except (TimeoutError, httpx.HTTPError, KeyError, ValueError, TypeError) as error:
            log.info("parserdata_price_check_incomplete", error_type=type(error).__name__)
        return []
