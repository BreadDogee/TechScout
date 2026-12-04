import asyncio
from datetime import date
from time import monotonic

import httpx

from techscout.adapters.web_search import model_words
from techscout.domain.models import Candidate


SUPPORT_PAGE = "https://trust.mi.com/misrc/updates/detail?tab=phone"
REGISTRY_URL = "https://trust.mi.com/bff/psti/phone/online"
PAGE_SIZE = 100


def support_dates(entries):
    dates = {}
    conflicts = set()
    for row in entries:
        try:
            name = model_words(row["productName"])
            launch = date.fromisoformat(row["launchTime"][:10])
            end = date.fromisoformat(row["eolTime"][:10])
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if not name or end <= launch or row.get("status") != 1:
            continue
        value = (launch, end)
        if name in dates and dates[name] != value:
            conflicts.add(name)
        dates[name] = value
    return {name: value for name, value in dates.items() if name not in conflicts}


class XiaomiSupportRegistry:
    def __init__(self):
        self.dates = {}
        self.refresh_after = 0.0
        self.lock = asyncio.Lock()

    async def get_dates(self):
        async with self.lock:
            if monotonic() < self.refresh_after:
                return self.dates
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    async def page(number):
                        reply = await client.post(REGISTRY_URL, json={"page": number, "pageSize": PAGE_SIZE})
                        reply.raise_for_status()
                        return reply.json()

                    first = await page(1)
                    remaining = (first["count"] + PAGE_SIZE - 1) // PAGE_SIZE
                    if not 1 <= remaining <= 8:
                        raise ValueError("Invalid Xiaomi registry page count")
                    rest = await asyncio.gather(*(page(number) for number in range(2, remaining + 1)))
                    updated = support_dates(row for payload in [first, *rest] for row in payload["data"])
                    if not updated:
                        raise ValueError("Empty Xiaomi registry")
                self.dates = updated
                self.refresh_after = monotonic() + 21_600
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                self.refresh_after = monotonic() + 60
            return self.dates

    async def apply(self, rows: list[Candidate]) -> list[Candidate]:
        eligible = {row.offer_id: model_words(row.name) for row in rows if row.region == "global"
                    and row.name.casefold().startswith(("xiaomi ", "poco ", "redmi "))}
        if not eligible:
            return rows
        dates = await self.get_dates()
        result = []
        for row in rows:
            value = dates.get(eligible.get(row.offer_id))
            if value is not None:
                launch, end = value
                specs = {"support_policy_url": SUPPORT_PAGE, "security_update_years": None}
                if (launch.month, launch.day) == (end.month, end.day):
                    specs["security_update_years"] = end.year - launch.year
                row = row.model_copy(update={"updates_until": end, "specs": row.specs.model_copy(update=specs)})
            result.append(row)
        return result
