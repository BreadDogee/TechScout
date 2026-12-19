import json
import re
from html import unescape
from urllib.parse import urlsplit


CARD_PATHS = {
    "market.yandex.ru": r"/card/[\w-]+/(\d+)/?",
    "dns-shop.ru": r"/product/([0-9a-f]{16})/[\w-]+/?",
    "wildberries.ru": r"/catalog/(\d+)/detail\.aspx",
}


def retailer_card(url):
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").removeprefix("www.")
        if parts.scheme != "https" or parts.username or parts.password or parts.port is not None:
            return None
    except ValueError:
        return None
    pattern = CARD_PATHS.get(host)
    if pattern and (match := re.fullmatch(pattern, parts.path)):
        return host, match[1]
    return None


def retailer_offer(url, html):
    card = retailer_card(url)
    if card is None:
        return None
    host = card[0]
    source = unescape(html)
    for raw in re.findall(r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(data, dict) or data.get("@type") != "Product":
            continue
        offer = data.get("offers")
        title = data.get("name")
        if not isinstance(offer, dict) or not isinstance(title, str):
            continue
        if (offer.get("@type") != "Offer" or offer.get("priceCurrency") != "RUB"
                or offer.get("availability") not in {"https://schema.org/InStock", "http://schema.org/InStock"}):
            continue
        price = str(offer.get("price"))
        if not re.fullmatch(r"[1-9]\d{3,5}(?:\.0+)?", price):
            continue
        if host == "market.yandex.ru":
            # Market may use an internal SKU here that differs from the card ID.
            if retailer_card(offer.get("url") or "") != card:
                continue
            # The structured offer can be the bank-card price. Match it to the
            # green price in the main widget before taking the paired ordinary price.
            pairs = re.findall(
                r'"type":"price","value":"(\d{4,6})(?:\.0+)?","unit":"₽"\}\],"feature":"GREEN_PRICE"'
                r'[^<]{0,650}?"type":"price","value":"(\d{4,6})(?:\.0+)?","unit":"₽"\}\],"feature":"GRAY_PRICE"',
                source,
            )
            ordinary = {int(regular) for bank, regular in pairs if int(bank) == int(price.split(".")[0])}
            if len(ordinary) != 1:
                continue
            regions = {value.casefold() for value in re.findall(r'"name":"Версия","value":"([^"]{1,40})"', source)}
            if len(regions) == 1:
                value = next(iter(regions))
                aliases = {"китай": "CN", "china": "CN", "китайская": "CN",
                           "глобальная": "Global", "международная": "Global"}
                title += " " + aliases.get(value, value)
            return title, ordinary.pop()
        if retailer_card(offer.get("url") or data.get("url") or "") == card:
            return title, int(price.split(".")[0])
    return None
