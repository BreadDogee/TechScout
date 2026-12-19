"""Check search discovery and direct price reading without updating the catalog."""

import argparse
import asyncio

import httpx

from techscout.adapters.web_search import WebSearch, matches_model, source_kind
from techscout.config import get_settings
from techscout.domain.models import Candidate
from techscout.services.catalog_research import listing_prices


async def check_search(phone: Candidate, web: WebSearch, client: httpx.AsyncClient, provider: str) -> int:
    storage = f"{phone.storage_gb // 1024} ТБ" if phone.storage_gb % 1024 == 0 else f"{phone.storage_gb} ГБ"
    query = f"site:market.yandex.ru/card {phone.name} {phone.ram_gb}/{storage}"
    try:
        if provider == "tavily":
            results = await web.tavily(client, f"{phone.name} купить {phone.region} {phone.ram_gb}/{storage}",
                                       ("market.yandex.ru",))
        else:
            results = await web.brave(client, query)
    except httpx.HTTPStatusError as error:
        print(f"{provider} вернул HTTP {error.response.status_code}.")
        return 2
    except (httpx.RequestError, ValueError):
        print(f"Не удалось получить ответ {provider}.")
        return 2

    links = {
        result.url.split("?", 1)[0]: result for result in results
        if source_kind(result.url) == "market" and matches_model(phone.name, result.title)
    }
    if not links:
        print(f"{provider} доступен. Прямых карточек этой модели в ответе нет.")
        return 1
    print(f"Прямых карточек модели в ответе {provider}: {len(links)}.")
    sources = await web.read_market_listings(phone.name, tuple(links))
    prices = listing_prices(sources, phone)
    for url, price in prices.items():
        print(f"{price:,} ₽ · {url}".replace(",", " "))
    if not prices:
        print("Цена для запрошенного региона и объёма памяти не подтверждена.")
        return 1
    return 0


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--region", choices=("cn", "global"), required=True)
    parser.add_argument("--ram", type=int, required=True)
    parser.add_argument("--storage", type=int, required=True)
    parser.add_argument("--provider", choices=("brave", "tavily"), default="brave")
    args = parser.parse_args()
    if args.ram <= 0 or args.storage <= 0:
        parser.error("Объёмы памяти должны быть больше нуля.")
    settings = get_settings()
    secret = settings.tavily_search_key if args.provider == "tavily" else settings.brave_search_key
    key = secret.get_secret_value().strip()
    if not key:
        print(f"Задайте TECHSCOUT_{args.provider.upper()}_SEARCH_KEY в локальном файле окружения Docker Compose.")
        return 2
    phone = Candidate(model_id="probe", offer_id="probe", sku="probe", name=args.name, region=args.region,
                      ram_gb=args.ram, storage_gb=args.storage, price_rub=0, delivery_rub=0,
                      price_reference="unverified", in_stock=False)
    async with httpx.AsyncClient(timeout=8) as client:
        web = WebSearch(tavily_key=key) if args.provider == "tavily" else WebSearch(brave_key=key)
        return await check_search(phone, web, client, args.provider)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
