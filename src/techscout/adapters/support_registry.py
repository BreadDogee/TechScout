import asyncio
from datetime import date
import re
from time import monotonic

import httpx

from techscout.adapters.web_search import PageText, model_words
from techscout.adapters.xiaomi_support import SUPPORT_PAGE, XiaomiSupportRegistry


PSTI = {
    "oneplus": "https://www.oneplus.com/uk/psti",
    "oppo": "https://www.oppo.com/uk/psti/",
}
VIVO = "https://www.vivo.com/en/security"
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
POLICY_FIELDS = {"os_update_years", "os_update_generations", "security_update_years", "support_policy_url"}


def explicit_policy(text):
    normalized = " ".join(text.casefold().split())
    fields = {}
    patterns = {
        "os_update_generations": r"(?<!\d)([1-9])\s*(?:major\s+)?(?:generations?\s+of\s+)?"
                                 r"(?:major\s+)?(?:android\s+(?:version\s+)?(?:os\s+)?|(?:android\s+)?os\s+)"
                                 r"(?:upgrades?|updates?)|(?<!\d)([1-9])\s*个\s*大版本(?:升级|更新)",
        "os_update_years": r"(?<!\d)([1-9])\s*years?\s+of\s+(?:android(?:\s+os)?|os)\s+(?:upgrades?|updates?)",
        "security_update_years": r"(?<!\d)([1-9])\s*(?:years?\s+of\s+(?:android\s+)?security\s+(?:patch(?:es)?|updates?)"
                                 r"|年\s*(?:的\s*)?安全(?:补丁|更新|维护))",
    }
    for field, pattern in patterns.items():
        hits = {int(next(group for group in match.groups() if group))
                for match in re.finditer(pattern, normalized)}
        if len(hits) == 1:
            fields[field] = hits.pop()
    return fields


def psti_rows(lines, brand, html=""):
    results = {}
    conflicts = set()
    embedded = re.findall(r"\{\s*['\"]?status['\"]?\s*:\s*['\"]1['\"]\s*,\s*"
                          r"['\"]?name['\"]?\s*:\s*['\"]([^'\"{}]+)['\"]\s*,\s*"
                          r"['\"]?date['\"]?\s*:\s*['\"](\d{4})/(\d{1,2})/(\d{1,2})['\"]\s*,?\s*\}", html)
    lines = [*lines, *(f"{name} {day}-{MONTHS[int(month) - 1]}-{year}" for name, year, month, day in embedded
                      if 1 <= int(month) <= 12)]
    for index, line in enumerate(lines):
        if index and re.fullmatch(r"\d{1,2}-[A-Za-z]{3}-\d{4}", line):
            line = lines[index - 1] + " " + line
        match = re.fullmatch(r"(.+?)\s+(\d{1,2})-([A-Za-z]{3})-(\d{4})", line)
        if not match:
            continue
        name, day, month, year = match.groups()
        key = model_words(name if name.casefold().startswith(brand + " ") else brand + " " + name)
        try:
            end = date(int(year), MONTHS.index(month.lower()) + 1, int(day))
        except ValueError:
            continue
        if key in results and results[key] != end:
            conflicts.add(key)
        results[key] = end
    return {key: value for key, value in results.items() if key not in conflicts}


def vivo_rows(lines, _html=""):
    results = {}
    for line in lines:
        match = re.fullmatch(r"(.+?)\s+End date:\s*(\d{2})/(\d{4})\s+at least\(Global?\).*?"
                             r"Shipped version:\s*Android\s*(\d+).*?Future version:\s*And(?:or|ro)id "
                             r"([\d& ]+)\s+at least\s*\(Global?\).*", line, re.I)
        if not match:
            continue
        model, month, year, shipped, versions = match.groups()
        try:
            end = date(int(year), int(month), 1)
            future = sorted(int(value) for value in re.findall(r"\d+", versions))
            if future == list(range(int(shipped) + 1, int(shipped) + 1 + len(future))) and future:
                results[model_words("Vivo " + model)] = end, len(future)
        except ValueError:
            continue
    return results


class SupportRegistry:
    registry_urls = {*PSTI.values(), VIVO, SUPPORT_PAGE}

    def __init__(self):
        self.xiaomi = XiaomiSupportRegistry()
        self.cache = {}
        self.lock = asyncio.Lock()

    async def lookup(self, url, parse):
        async with self.lock:
            cached, expires = self.cache.get(url, ({}, 0))
            if monotonic() < expires:
                return cached
        try:
            async with httpx.AsyncClient(timeout=6, follow_redirects=True) as client:
                reply = await client.get(url)
                reply.raise_for_status()
            page = PageText()
            page.feed(reply.text)
            page.flush()
            result = parse(page.lines, reply.text)
        except (httpx.HTTPError, ValueError):
            result = {}
        async with self.lock:
            self.cache[url] = (result or cached, monotonic() + (21600 if result else 60))
        return result or cached

    async def apply(self, rows):
        brands = {row.name.split()[0].casefold() for row in rows if row.region == "global"}
        pages = {url: (lambda lines, html, brand=brand: psti_rows(lines, brand, html))
                 for brand, url in PSTI.items() if brand in brands}
        if "vivo" in brands:
            pages[VIVO] = vivo_rows
        xiaomi, *datasets = await asyncio.gather(self.xiaomi.apply(rows),
                                                    *(self.lookup(url, parse) for url, parse in pages.items()))
        found = dict(zip(pages, datasets))
        enriched = []
        for row in xiaomi:
            brand = row.name.split()[0].casefold()
            url = PSTI.get(brand, VIVO)
            value = found.get(url, {}).get(model_words(row.name)) if row.region == "global" else None
            if value:
                end, fields = value, {}
                if brand == "vivo":
                    end, generations = value
                    fields["os_update_generations"] = generations
                fields["support_policy_url"] = url
                row = row.model_copy(update={"updates_until": end, "specs": row.specs.model_copy(update=fields)})
            enriched.append(row)
        return enriched
