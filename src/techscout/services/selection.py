from datetime import date
from hashlib import sha256
from uuid import uuid4
from collections.abc import Callable
from techscout.domain.models import Profile, Selection
from techscout.domain.ranking import nearest_candidates, rank_candidates
from techscout.domain.errors import ProfileNotConfirmed
from techscout.ports.repository import Repository
from techscout.services.live_check import LiveCheck, partial_profile


def has_catalog_basis(profile: Profile) -> bool:
    return bool(profile.requested_models or profile.scenario or profile.priorities or profile.filters
                or profile.fact_filters or profile.min_storage_gb or profile.nfc_required or profile.years
                or profile.budget_rub is not None)


class SelectionService:
    def __init__(self, repository: Repository, clock: Callable[[], date] = date.today,
                 web_check: LiveCheck | None = None):
        self.repository = repository
        self.clock = clock
        self.web_check = web_check

    async def create(self, profile: Profile, key: str | None = None) -> tuple[Selection, bool]:
        if not profile.confirmed:
            raise ProfileNotConfirmed("Сначала подтвердите профиль")
        rows = await self.repository.candidates()
        if profile.requested_models:
            rows = [row for row in rows if row.name in profile.requested_models]
        today = self.clock()
        ranking_profile = profile
        if self.web_check and profile.live_check:
            rows, notes = await self.web_check.check(rows, profile, today)
            ranking_profile, missing = partial_profile(profile, rows)
        else:
            notes, missing = {}, ()
        evidence_only = bool(missing) and not has_catalog_basis(ranking_profile)
        if evidence_only:
            rows = [row for row in rows if set(missing) <= {match.label for match in notes.get((row.name, row.region), ())}]
        items = rank_candidates(rows, ranking_profile, today)
        for item in items:
            for entry in (item, *item.editions):
                candidate = entry.candidate
                matches = notes.get((candidate.name, candidate.region), ())
                entry.request_matches.extend(matches)
                answered = {match.label for match in matches}
                entry.tradeoffs.extend(f"«{label}» — пока не подтверждено каталогом и найденными источниками."
                                       for label in missing if label not in answered)
        fields = "память и дополнительные фильтры" if profile.budget_rub is None else "бюджет, память и дополнительные фильтры"
        hint = f"Нет вариантов по всем обязательным условиям. Проверьте {fields}. У части моделей характеристики могут быть неизвестны."
        if evidence_only:
            hint = "Не удалось подтвердить это свойство. Уточните модель или добавьте другой критерий выбора."
        elif profile.scenario == "no_throttle":
            hint = "Для подходящих моделей не подтвердилось отсутствие просадки CPU в 15-минутном тесте. Для сравнения частичной просадки попробуйте «стабильная производительность под длительной нагрузкой»."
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
        if selection.profile.live_check:
            ranking_profile, missing = partial_profile(selection.profile, rows)
            if missing and not has_catalog_basis(ranking_profile):
                return []
        if selection.profile.requested_models:
            rows = [row for row in rows if row.name in selection.profile.requested_models]
        return nearest_candidates(rows, selection.profile, self.clock())
