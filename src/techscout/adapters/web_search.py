import asyncio
import base64
import re
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import httpx
from techscout.adapters.ozon import confirmed_edition, listing_id
from techscout.adapters.retailer import retailer_card, retailer_offer
from techscout.adapters.stress_tests import EDITORIAL_LABS, STRESS_QUERY


OFFICIAL = ("apple.com", "oppo.com", "vivo.com", "iqoo.com", "oneplus.com", "mi.com",
            "po.co", "honor.com", "samsung.com", "google.com", "realme.com", "motorola.com", "vivo.com.cn",
            "m.vivo.com.cn", "global.redmagic.gg")
REVIEWS = ("nanoreview.net", "gsmarena.com", "tomsguide.com", "phonearena.com", "youtube.com",
           "androidauthority.com", "techadvisor.com", "techradar.com", *sorted(EDITORIAL_LABS))
MARKET = ("ozon.ru",)
CHINESE_TOPICS = (
    (r"lte|диапазон|частот|связ|band", "网络频段"),
    (r"обновлен|прошив|поддержк|патч|security|update", "系统升级 安全更新"),
    (r"заряд|аккумулят|автоном|battery|charg", "电池 充电 续航"),
    (r"мерцан|шим|pwm|экран|display", "屏幕 频闪 调光"),
    (r"фото|видео|камер|кадр|camera|video", "摄像头 视频录制"),
    (r"стресс|троттл|стабил|3dmark|throttl", "性能 压力测试 CPU 降频 实测"),
)


def chinese_topics(focus: str) -> str:
    return " ".join(topic for pattern, topic in CHINESE_TOPICS if re.search(pattern, focus, re.I))


def source_kind(url: str) -> str | None:
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or parts.username or parts.password or parts.port is not None:
            return None
    except ValueError:
        return None
    if retailer_card(url):
        return "market"
    if (host in {"4pda.to", "www.4pda.to"} and parts.path == "/forum/index.php"
            and re.fullmatch(r"\d+", parse_qs(parts.query).get("showtopic", [""])[0])):
        return "forum"
    for kind, domains in (("official", OFFICIAL), ("review", REVIEWS), ("market", MARKET)):
        if host in domains or host.removeprefix("www.") in domains or host in {"support.apple.com", "consumer.huawei.com", "news.samsung.com"}:
            if host.removeprefix("www.") == "google.com" and not parts.path.startswith("/store/"):
                return None
            if kind == "market" and not re.fullmatch(r"/product/(?:[\w-]+-)?\d+/?", parts.path):
                return None
            return kind
    return None


def direct_result(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.netloc == "www.bing.com" and parts.path == "/ck/a":
        encoded = parse_qs(parts.query).get("u", [""])[0]
        if encoded.startswith("a1"):
            try:
                token = encoded[2:]
                return base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
            except ValueError:
                return url
    return url


class PageText(HTMLParser):
    block = {"title", "h1", "h2", "h3", "h4", "p", "tr", "option", "li", "section", "div"}
    noise = {"script", "style", "svg", "template", "noscript", "nav", "footer", "header"}
    discussion = re.compile(r"(?:^|[\s_-])(?:comments?|discussion|disqus|ugc|user-reviews?)(?:$|[\s_-])", re.I)

    def __init__(self):
        super().__init__()
        self.lines: list[str] = []
        self.line: list[str] = []
        self.ignored: list[str] = []
        self.title = ""
        self.in_title = False
        self.memory_selector = False
        self.configurations: list[tuple[int, int]] = []

    def flush(self):
        if line := " ".join(" ".join(self.line).split()):
            self.lines.append(line)
        self.line.clear()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        container = " ".join(attributes.get(key) or "" for key in ("id", "class", "itemprop"))
        if (tag in self.noise or tag in self.ignored
                or tag in {"div", "section", "article", "aside", "ul", "ol"} and self.discussion.search(container)):
            self.ignored.append(tag)
        if self.ignored:
            return
        if tag == "select":
            self.memory_selector = attributes.get("name") == "first_r"
        if tag in self.block:
            self.flush()
        self.in_title = self.in_title or tag == "title"

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return
        if tag == "title":
            self.in_title = False
        if tag == "option" and self.memory_selector:
            option = re.fullmatch(r"\s*(\d{1,2})\s*/\s*(\d{2,4})\s*(?:GB|ГБ)\s*", " ".join(self.line), re.I)
            if option:
                self.configurations.append((int(option[1]), int(option[2])))
        if tag == "select":
            self.memory_selector = False
        if tag in self.block:
            self.flush()

    def handle_data(self, data):
        if not self.ignored:
            self.line.append(data)
            if self.in_title:
                self.title += data

    def content(self, kind: str, focus: str = "") -> str:
        self.flush()
        if kind == "market":
            words = re.compile(r"\bкупить\b|банкам|₽|Артикул|ГБ|доставк|пошлин|перейти в магазин", re.I)
        else:
            words = re.compile(
                r"\b(?:gb|tb|ram|rom)\b|ОЗУ|ГБ|ТБ|\d+GB|\d+TB|storage|capacity|charger|charging|battery|"
                r"обновлен|аккумулятор|зарядк|миллиампер|processor|chipset|Snapdragon|Dimensity|AnTuTu|Geekbench|"
                r"WiFi Websurfing|web browsing|battery runtime|\bmAh\b|\bnits\b|\bHz\b|"
                r"security|update|eSIM|NFC|HDR|телефото|ultra wide|display|Android|iOS|OS upgrades|"
                r"селфи|фронтал|selfie|front.facing|front.camera|telephoto|fingerprint|сканер отпечат|"
                r"инфракрасн|ик-порт|infrared|liDAR|лидар|"
                r"stress test|throttl|Wild Life|China version|Chinese version|global version|frame rate|\bfps\b|\bPWM\b|ШИМ|modulation|amplitude|"
                r"\bLTE\b|\bVoLTE\b|TD-LTE|FDD-LTE|band\s+\d|网络频段|系统升级|安全更新|视频录制|电池|充电|摄像头", re.I
            )
        relevant = list(dict.fromkeys(line for line in self.lines if words.search(line)))
        # A measurement can occupy a table cell separate from its label.
        measurements = [line for line in self.lines if "wifi websurfing" in line.casefold()]
        if kind == "market":
            return "\n".join(self.lines[:32] + relevant[:32])[:4000]
        terms = {term for term in re.findall(r"[^\W_]+", focus.casefold()) if len(term) >= 3}
        terms.update(chinese_topics(focus).split())
        focused = sorted(dict.fromkeys(self.lines), key=lambda line: sum(term in line.casefold() for term in terms),
                         reverse=True)[:12] if terms else []
        return "\n".join(dict.fromkeys(focused + self.lines[:12] + measurements[:4] + relevant[:120]))[:8000]


@dataclass(frozen=True)
class Evidence:
    url: str
    title: str
    text: str
    kind: str
    fetched: bool = False
    configurations: tuple[tuple[int, int], ...] = ()
    seller_answers: tuple[str, ...] = ()
    regular_price: int | None = None
    references: tuple[str, ...] = ()


class ForumReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = {}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        url = dict(attrs).get("href") or ""
        if source_kind(url) in {"official", "review"} and len(url) <= 1000:
            self.urls.setdefault(url.split("#", 1)[0], None)


def name_key(value: str) -> str:
    value = value.replace("一加", "OnePlus ").replace("荣耀", "Honor ").replace("小米", "Xiaomi ")
    value = value.replace("超能版", " Super ").replace("至尊版", " Ultra ")
    value = value.casefold().replace("самсунг", "samsung").replace("галакси", "galaxy").replace("ультра", "ultra")
    value = re.sub(r"\b[сcs](\d{2})(?=\s|ultra\b|$)", r"s\1", value)
    value = re.sub(r"\b(s\d{2})(?=ultra\b)", r"\1 ", value)
    value = re.sub(r"\b(find\s+x\d+)e(?:5g)?\b", r"\1 e", value)
    value = re.sub(r"\biqoo(?=\d)", "iqoo ", value)
    return " ".join(re.findall(r"[^\W_]+", value))


def model_words(name: str) -> str:
    name = re.sub(r"\b(magic|neo)\s+(\d)", r"\1\2", name_key(name))
    return re.sub(r"^(?:apple |(?:samsung )?galaxy |samsung (?=s\d)|vivo (?=iqoo)|xiaomi (?=redmi))", "", name)


def matches_model(name: str, title: str) -> bool:
    words = model_words(name)
    if words.startswith("oppo find "):
        words = words.removeprefix("oppo ")
    return bool(re.search(rf"\b{re.escape(words)}\b(?!\s+(?:pro|max|ultra|plus|super|lite|neo|fe|e|t|r)\b)",
                          re.sub(r"\b(magic|neo)\s+(\d)", r"\1\2", name_key(title))))


def known_pages(name: str) -> list[str]:
    key = name_key(name)
    words = model_words(name)
    slug = words.replace(" ", "-")
    pages = []
    if key.startswith("apple ") or key.startswith("iphone "):
        pages.extend(f"https://www.apple.com/{region}{slug}/specs/" for region in ("", "es/"))
        if slug == "iphone-18-pro-max":
            pages.extend(f"https://support.apple.com/{locale}/148591" for locale in ("en-us", "es-es"))
    if key.startswith("oppo find "):
        pages.extend(f"https://www.oppo.com/{locale}/smartphones/series-find-x/{slug.removeprefix('oppo-')}/specs/"
                     for locale in ("en", "cn", "ru"))
    if key.startswith("samsung galaxy "):
        pages.append(f"https://www.samsung.com/uk/smartphones/galaxy-{slug}/specs/")
    if key.startswith("vivo x"):
        pages.append(f"https://www.vivo.com/en/products/param/{slug.removeprefix('vivo-')}")
        pages.append(f"https://www.vivo.com.cn/vivo/param/{slug.removeprefix('vivo-').replace('-', '')}")
    if words.startswith("iqoo "):
        pages.append(f"https://www.iqoo.com/ru/products/param/{slug}")
        pages.append(f"https://www.vivo.com.cn/vivo/param/{words.replace(' ', '')}")
    if key.startswith("oneplus "):
        pages.append(f"https://www.oneplus.com/cn/{slug.removeprefix('oneplus-')}/specs")
        pages.append(f"https://www.oneplus.com/global/{slug.removeprefix('oneplus-')}/specs")
    if key.startswith("poco "):
        pages.append(f"https://www.po.co/global/product/{slug}/specs/")
    if key.startswith("xiaomi "):
        pages.extend((f"https://www.mi.com/global/product/{slug}/specs/", f"https://www.mi.com/prod/{slug}/specs"))
    if key.startswith("honor magic"):
        honor_slug = re.sub(r"magic-(?=\d)", "magic", slug)
        pages.extend(f"https://www.honor.com/{locale}/phones/{honor_slug}/spec/" for locale in ("global", "cn"))
    for locale in ("ru", "en"):
        model = f"xiaomi {key}" if key.startswith(("poco ", "redmi ")) else key
        pages.append(f"https://nanoreview.net/{locale}/phone/{model.replace(' ', '-')}")
    return pages


class WebSearch:
    def __init__(self, key: str = "", *, browser_url: str = "", gemini_key: str = "",
                 gemini_model: str = "gemini-2.5-flash", brave_key: str = "", tavily_key: str = ""):
        self.key = key
        self.browser_url = browser_url.rstrip("/")
        self.gemini_key = gemini_key
        self.gemini_model = gemini_model
        self.brave_key = brave_key
        self.tavily_key = tavily_key

    async def read_market_listings(self, name: str, ids: tuple[str, ...]) -> list[Evidence]:
        async with httpx.AsyncClient(timeout=7, follow_redirects=False) as client:
            urls = (ident if retailer_card(ident) else f"https://www.ozon.ru/product/{ident}/"
                    for ident in ids if retailer_card(ident) or (ident.isascii() and ident.isdigit()))
            results = await asyncio.gather(*(self.read(
                client, Evidence(url, name, "", "market"),
                name, "market",
            ) for url in urls), return_exceptions=True)
        return [item for item in results if isinstance(item, Evidence)]

    async def bing(self, client, query: str) -> list[Evidence]:
        reply = await client.get("https://www.bing.com/search", params={"q": query, "format": "rss"})
        reply.raise_for_status()
        return [Evidence(item.findtext("link", ""), item.findtext("title", ""),
                         item.findtext("description", ""), "")
                for item in ElementTree.fromstring(reply.content).findall("./channel/item")][:10]

    async def ollama(self, client, query: str) -> list[Evidence]:
        reply = await client.post("https://ollama.com/api/web_search", headers={"Authorization": f"Bearer {self.key}"},
                                  json={"query": query, "max_results": 6})
        reply.raise_for_status()
        return [Evidence(result["url"], result["title"], result["content"], "")
                for result in reply.json()["results"]]

    async def brave(self, client, query: str) -> list[Evidence]:
        reply = await client.get("https://api.search.brave.com/res/v1/web/search",
                                 headers={"X-Subscription-Token": self.brave_key},
                                 params={"q": query, "search_lang": "ru", "count": 8})
        reply.raise_for_status()
        return [Evidence(result["url"], result["title"], result.get("description", ""), "")
                for result in reply.json().get("web", {}).get("results", [])]

    async def tavily(self, client, query: str, domains: tuple[str, ...]) -> list[Evidence]:
        reply = await client.post("https://api.tavily.com/search",
                                  headers={"Authorization": f"Bearer {self.tavily_key}"},
                                  json={"query": query, "search_depth": "basic", "auto_parameters": False,
                                        "include_domains": domains, "max_results": 8})
        reply.raise_for_status()
        return [Evidence(result["url"], result["title"], "", "")
                for result in reply.json().get("results", []) if source_kind(result.get("url", ""))]

    async def browser(self, client, query: str, provider: str) -> list[Evidence]:
        reply = await client.get(self.browser_url + "/search", params={"q": query, "provider": provider}, timeout=10)
        reply.raise_for_status()

        async def convert(item):
            url = direct_result(item["url"])
            if provider == "google" and url.startswith("https://www.google.com/goto?"):
                redirect = await client.get(url, timeout=3)
                url = redirect.headers.get("location", "")
            return Evidence(url, item["title"], item["text"], "market" if provider == "offer" else "",
                            provider == "offer", seller_answers=tuple(item.get("seller_answers", [])))

        results = await asyncio.gather(*(convert(item) for item in reply.json()[:12]), return_exceptions=True)
        return [item for item in results if isinstance(item, Evidence)]

    async def gemini(self, client, query: str) -> list[Evidence]:
        reply = await client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.gemini_model}:generateContent",
            headers={"x-goog-api-key": self.gemini_key},
            json={"contents": [{"parts": [{"text": "Find exact public sources for this smartphone query: " + query
                      + ". Return the direct manufacturer, review, or marketplace product URLs."}]}],
                  "tools": [{"google_search": {}}], "generationConfig": {"maxOutputTokens": 600}},
            timeout=10,
        )
        reply.raise_for_status()
        links = {}
        for candidate in reply.json().get("candidates", []):
            for chunk in candidate.get("groundingMetadata", {}).get("groundingChunks", []):
                source = chunk.get("web", {})
                if source.get("uri"):
                    links[source["uri"]] = source.get("title", "")
            for part in candidate.get("content", {}).get("parts", []):
                for url in re.findall(r"https://[^\s<>()\]]+", part.get("text", "")):
                    links.setdefault(url.rstrip(".,"), "")

        async def resolve(url, title):
            if url.startswith("https://vertexaisearch.cloud.google.com/grounding-api-redirect/"):
                redirect = await client.get(url, timeout=3)
                url = redirect.headers.get("location", "")
            return Evidence(url, title, "", "") if source_kind(url) else None

        results = await asyncio.gather(*(resolve(url, title) for url, title in list(links.items())[:12]),
                                       return_exceptions=True)
        return [item for item in results if isinstance(item, Evidence)]

    async def search(self, name: str, saved_urls: tuple[str, ...] = (), *, focus: str = "",
                     offers_only: bool = False, market_variants: tuple[str, ...] = (),
                     include_market: bool = True) -> list[Evidence]:
        normalized = re.sub(r"^Vivo (?=iQOO)", "", name, flags=re.I)
        normalized = re.sub(r"Neo(?=\d)", "Neo ", normalized, flags=re.I)
        price_query = f'{normalized} смартфон Ozon купить'
        targeted = [f'site:ozon.ru/product "{normalized}" {variant}' for variant in market_variants]
        queries = [*targeted, f'site:ozon.ru/product {price_query}'] if include_market else []
        regional_query = f'site:ozon.ru/product "{normalized}" (CN OR Ростест OR Global)'
        index_queries = [regional_query] if include_market else []
        retailer_queries = []
        if include_market:
            for variant in market_variants or ("CN OR Global",):
                retailer_queries.append(f'site:market.yandex.ru/card {normalized} {variant}')
                if variant.startswith("Global") or not market_variants:
                    retailer_queries.append(f'site:dns-shop.ru/product {normalized} {variant}')
        index_queries = [*retailer_queries, *index_queries]
        if not offers_only:
            queries.extend((f'{normalized} specifications official', f'{normalized} benchmark review {focus}'))
            if STRESS_QUERY in focus:
                queries.extend((f'"{normalized}" site:notebookcheck.net Wild Life Stress Test Stability',
                                f'"{normalized}" site:gsmarena.com CPU throttling sustained performance',
                                f'"{normalized}" CPU Throttling Test 15 minutes long load',
                                f'"{normalized}" site:3elife.net CPU 降频 压力测试',
                                f'"{normalized}" стресс тест троттлинг обзор',
                                f'"{normalized}" site:4pda.to/forum троттлинг стресс тест'))
            elif focus:
                queries.append(f'"{normalized}" site:4pda.to/forum {focus}')
            if re.match(r"(?:vivo|iqoo|oppo|oneplus|xiaomi|redmi|honor|poco)\b", normalized, re.I):
                queries.append(f'{normalized} 参数 {chinese_topics(focus)} 官方')
                if focus:
                    queries.append(f'{normalized} site:ithome.com 评测 实测 散热')
        async with httpx.AsyncClient(timeout=7, follow_redirects=False, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Accept-Language": "ru,en;q=0.8",
        }) as client:
            lookups = [self.bing(client, query) for query in [*queries, *index_queries]]
            if self.key:
                lookups.extend(self.ollama(client, query) for query in queries)
            if self.brave_key:
                lookups.extend(self.brave(client, query) for query in [*queries, *index_queries])
            if self.tavily_key:
                if include_market and (offers_only or not focus):
                    query = f"{normalized} купить {' или '.join(market_variants[:4])}"
                    # Market cards are currently the retailer source we can read
                    # directly on this deployment. Other sources still have their
                    # own discovery queries and previously saved listings.
                    domains = ("market.yandex.ru",)
                else:
                    query = f"{normalized} {focus or 'характеристики обзор'}"
                    domains = (*OFFICIAL, *REVIEWS, "4pda.to")
                lookups.append(self.tavily(client, query, domains))
            if self.browser_url:
                browser_query = (targeted[0] if offers_only and targeted else
                                 f'"{normalized}" CPU Throttling Test stress stability' if STRESS_QUERY in focus
                                 else queries[-1] if focus else queries[0])
                lookups.extend((self.browser(client, browser_query, "google"),
                                self.browser(client, queries[-1], "bing")))
                if retailer_queries:
                    lookups.append(self.browser(client, retailer_queries[0], "google"))
                if include_market:
                    lookups.append(self.browser(client, normalized + " смартфон", "ozon"))
            if self.gemini_key:
                configurations = "; ".join(market_variants)
                if include_market:
                    lookups.append(self.gemini(client, regional_query + ". Найди отдельные объявления для: "
                                               + (configurations or "CN и Global (EAC)")))
                if focus:
                    lookups.append(self.gemini(client, f"{normalized}. {focus}"))
            batches = await asyncio.gather(*lookups, return_exceptions=True)
            direct = (*(() if offers_only else known_pages(name)), *saved_urls)
            index = {url: Evidence(url, name, "", "") for url in direct}
            for batch in batches:
                if isinstance(batch, list):
                    for result in batch:
                        kind = source_kind(result.url)
                        if kind and matches_model(name, result.title + " " + urlsplit(result.url).path.replace("-", " ")):
                            url = result.url.split("?")[0] if kind == "market" else result.url
                            index.setdefault(url, Evidence(url, result.title, result.text, kind))
            limits = {"official": 5, "review": 11, "market": max(8, min(18, len(targeted) * 3)), "forum": 2,
                      "market.yandex.ru": 7 if offers_only else 4, "dns-shop.ru": 4, "wildberries.ru": 0}
            queued = Counter()
            requests = []
            for item in index.values():
                kind = source_kind(item.url)
                retailer = retailer_card(item.url)
                queue_key = retailer[0] if retailer else kind
                if (kind and (not offers_only or kind == "market") and (include_market or kind != "market")
                        and queued[queue_key] < limits[queue_key]):
                    queued[queue_key] += 1
                    requests.append(self.read(client, item, name, kind, focus))
            responses = await asyncio.gather(*requests, return_exceptions=True)
            read = [item for item in responses if isinstance(item, Evidence)]
            references = dict.fromkeys(url for item in read for url in item.references if url not in index)
            extra = await asyncio.gather(*(self.read(client, Evidence(url, name, "", ""), name, source_kind(url), focus)
                                           for url in list(references)[:4]), return_exceptions=True)
        return [item for item in [*read, *extra] if isinstance(item, Evidence) and item.kind != "forum"]

    async def read(self, client, item: Evidence, name: str, kind: str, focus: str = "") -> Evidence | None:
        retailer = retailer_card(item.url)
        try:
            async with client.stream("GET", item.url) as reply:
                reply.raise_for_status()
                if "html" not in reply.headers.get("content-type", ""):
                    return None
                content = bytearray()
                async for chunk in reply.aiter_bytes():
                    content.extend(chunk)
                    if len(content) >= (3_500_000 if retailer else 1_500_000):
                        break
                html = content.decode(reply.encoding or "utf-8", errors="replace")
                if kind == "forum":
                    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
                    if title and matches_model(name, title[1]):
                        references = ForumReferences()
                        references.feed(html)
                        urls = sorted(references.urls, key=lambda url: not matches_model(name, urlsplit(url).path))
                        return Evidence(item.url, title[1], "", kind, True, references=tuple(urls[:8]))
                    return None
                if retailer:
                    offer = retailer_offer(item.url, html)
                    if offer and matches_model(name, offer[0]):
                        return Evidence(item.url, offer[0], "", kind, True, regular_price=offer[1])
                    return None
                parser = PageText()
                parser.feed(html)
                if matches_model(name, parser.title):
                    memory = tuple(parser.configurations) if urlsplit(item.url).hostname == "nanoreview.net" else ()
                    content = parser.content(kind, focus)
                    if STRESS_QUERY in focus and kind == "review":
                        sections = ["\n".join(parser.lines[i:i + 16]) for i, line in enumerate(parser.lines)
                                    if line == "Wild Life Stress Test Stability"]
                        content = "\n".join([*sections[:2], content])
                    direct = Evidence(item.url, parser.title, content, kind, True, memory)
                    if kind != "market" or not self.browser_url or confirmed_edition(parser.title, name) in {"cn", "global"}:
                        return direct
                    rendered = await self.read_browser_offer(client, item, name)
                    return rendered or direct
        except (httpx.HTTPError, ValueError):
            pass
        if self.browser_url and kind == "market" and not retailer:
            return await self.read_browser_offer(client, item, name)
        if item.text and kind != "market":
            return Evidence(item.url, item.title, " ".join(item.text.split())[:1500], kind)
        return None

    async def read_browser_offer(self, client, item, name):
        try:
            clean_url = item.url.split("?")[0].rstrip("/") + "/"
            rendered = await self.browser(client, clean_url, "offer")
            if (rendered and source_kind(rendered[0].url) == "market"
                    and listing_id(rendered[0].url) == listing_id(clean_url)
                    and matches_model(name, rendered[0].title)):
                return rendered[0]
        except (httpx.HTTPError, ValueError, KeyError):
            pass
        return None
