import asyncio
from techscout.domain.models import Candidate, ImportReport, MemoryConfiguration, Selection
from techscout.domain.errors import IdempotencyConflict
from techscout.domain.filters import PhoneSpecs
from techscout.services.imports import parse_rows


class MemoryRepository:
    def __init__(self, candidates: list[Candidate] | None = None):
        self._candidates = {c.offer_id: c for c in candidates or []}
        self._specs: dict[str, PhoneSpecs] = {}
        for candidate in self._candidates.values():
            self._merge_specs(candidate)
        self._selections: dict[str, Selection] = {}
        self._keys: dict[str, tuple[str, str]] = {}
        self._imports: dict[str, tuple[str, ImportReport]] = {}
        self._lock = asyncio.Lock()
        self._price_checks = {}

    async def ready(self):
        return True

    async def candidates(self):
        groups: dict[tuple[str, str], set[tuple[int, int | None]]] = {}
        for c in self._candidates.values():
            groups.setdefault((c.model_id, c.region), set()).add((c.storage_gb, c.ram_gb))
        configurations = {
            key: [MemoryConfiguration(storage_gb=storage, ram_gb=ram)
                  for storage, ram in sorted(numbers, key=lambda pair: (pair[0], pair[1] or 0))]
            for key, numbers in groups.items()
        }
        return [c.model_copy(update={"specs": self._specs[c.model_id],
                                    "configurations": configurations[c.model_id, c.region]})
                for c in self._candidates.values() if c.region.strip().lower() != "kr"]

    def _merge_specs(self, candidate: Candidate) -> None:
        existing = self._specs.get(candidate.model_id, PhoneSpecs())
        self._specs[candidate.model_id] = existing.model_copy(update=candidate.specs.model_dump(exclude_none=True))

    async def price_checks(self):
        return dict(self._price_checks)

    async def remember_price_sources(self, sources):
        async with self._lock:
            for offer_id, ids in sources.items():
                previous, attempted = self._price_checks.get(offer_id, ((), None))
                if offer_id in self._candidates and not previous:
                    self._price_checks[offer_id] = (tuple(ids), attempted)

    async def claim_price_check(self, row, today, cutoff):
        async with self._lock:
            ids, attempted = self._price_checks.get(row.offer_id, ((), None))
            stored = self._candidates.get(row.offer_id)
            if not stored or not stored.is_active or not same_configuration(stored, row):
                return False
            if (attempted and attempted > cutoff) or (
                stored.price_checked_on and stored.price_checked_on != row.price_checked_on
                and stored.price_checked_on > cutoff
            ):
                return False
            self._price_checks[row.offer_id] = (ids, today)
            return True

    async def save_market_price(self, row, ids):
        async with self._lock:
            stored = self._candidates.get(row.offer_id)
            attempted = self._price_checks.get(row.offer_id, ((), None))[1]
            if (not stored or not stored.is_active or not same_configuration(stored, row)
                    or row.price_checked_on != attempted
                    or (stored.price_checked_on and stored.price_checked_on > row.price_checked_on)):
                return False
            self._candidates[row.offer_id] = stored.model_copy(update=row.model_dump(include={
                "price_rub", "price_checked_on", "price_reference", "is_demo", "in_stock", "delivery_rub",
            }))
            self._price_checks[row.offer_id] = (tuple(ids), attempted)
            return True

    async def save_selection(self, selection, key, fingerprint):
        async with self._lock:
            if key and key in self._keys:
                stored, old_digest = self._keys[key]
                if old_digest != fingerprint:
                    raise IdempotencyConflict("Ключ уже использован для других условий")
                return self._selections[stored], False
            self._selections[selection.id] = selection
            if key:
                self._keys[key] = (selection.id, fingerprint)
            return selection, True

    async def selection(self, selection_id):
        return self._selections.get(selection_id)

    async def exclude(self, model_id, *, actor=None):
        found = False
        async with self._lock:
            for k, candidate in self._candidates.items():
                if candidate.model_id == model_id:
                    self._candidates[k] = candidate.model_copy(update={"is_active": False})
                    found = True
        return found

    async def create_import(self, import_id, kind, content, file_name, actor):
        self._imports[import_id] = (content, ImportReport(id=import_id, status="uploaded"))

    async def process_import(self, import_id):
        async with self._lock:
            if import_id not in self._imports:
                return None
            content, previous = self._imports[import_id]
            if previous.status == "completed":
                return previous
            candidates, rows = parse_rows(content)
            for c in candidates:
                self._candidates[c.offer_id] = c
                self._merge_specs(c)
            report = ImportReport(id=import_id, status="completed", accepted_count=len(candidates),
                                  rejected_count=len(rows) - len(candidates), rows=rows)
            self._imports[import_id] = (content, report)
            return report

    async def report(self, import_id):
        return self._imports[import_id][1] if import_id in self._imports else None


def same_configuration(left, right):
    return (left.region, left.storage_gb, left.ram_gb) == (right.region, right.storage_gb, right.ram_gb)
