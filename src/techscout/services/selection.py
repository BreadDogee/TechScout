from datetime import date
from hashlib import sha256
from uuid import uuid4
from collections.abc import Callable
from techscout.domain.models import Profile, Selection
from techscout.domain.ranking import nearest_candidates, rank_candidates
from techscout.domain.errors import ProfileNotConfirmed
from techscout.ports.repository import Repository


class SelectionService:
    def __init__(self, repository: Repository, clock: Callable[[], date] = date.today):
        self.repository = repository
        self.clock = clock

    async def create(self, profile: Profile, key: str | None = None) -> tuple[Selection, bool]:
        if not profile.confirmed:
            raise ProfileNotConfirmed("Сначала подтвердите профиль")
        rows = await self.repository.candidates()
        if profile.requested_models:
            rows = [row for row in rows if row.name in profile.requested_models]
        today = self.clock()

        items = rank_candidates(rows, profile, today)[:3]
        hint = "Нет вариантов по всем обязательным условиям. Уточните бюджет, память или дополнительные фильтры."
        selection = Selection(id=str(uuid4()), profile=profile, status="found" if items else "empty",
                              items=items, relax_hint=None if items else hint)
        canonical = profile.model_copy(update={"filters": dict(sorted(profile.filters.items()))})
        # Older idempotency keys still match profiles that omit the new optional fields.
        omit = {name for name in ("filters", "fact_filters", "unverified_requests", "scenario",
                                  "requested_models", "live_check")
                if not getattr(profile, name)}
        serialized = canonical.model_dump_json(exclude=omit)
        digest = sha256(serialized.encode()).hexdigest()
        return await self.repository.save_selection(selection, key, digest)

    async def alternatives(self, selection: Selection):
        if selection.status != "empty" or selection.profile.scenario == "no_throttle":
            return []
        rows = await self.repository.candidates()
        if selection.profile.requested_models:
            rows = [row for row in rows if row.name in selection.profile.requested_models]
        return nearest_candidates(rows, selection.profile, self.clock())
