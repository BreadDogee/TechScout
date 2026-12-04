from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .filters import Criterion, FILTER_LIMITS, FactConstraint, FilterChoice, PhoneSpecs


PHOTO_VIDEO_RESULT_LIMIT = 9


class Profile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    budget_rub: Annotated[Decimal, Field(gt=0, le=10_000_000, decimal_places=2)] | None = Field(
        description="Потолок цены в рублях. null означает явно выбранный режим без лимита.",
    )
    nfc_required: bool = False
    min_storage_gb: int = Field(0, ge=0, le=2048)
    years: int = Field(0, ge=0, le=10)
    priorities: tuple[Literal["camera", "battery", "performance"], ...] = ()
    scenario: Literal["photo_video", "photo", "video", "main_camera", "gaming", "gaming_general", "balance",
                      "compact", "pwm", "os_speed", "ram", "sustained", "no_throttle", "foldable", "flip"] | None = None
    requested_models: tuple[Annotated[str, Field(min_length=2, max_length=100)], ...] = Field(default=(), max_length=2)
    live_check: bool = False
    confirmed: bool = False
    filters: dict[Criterion, FilterChoice] = Field(default_factory=dict)
    fact_filters: tuple[FactConstraint, ...] = Field(default=(), max_length=8)
    unverified_requests: tuple[Annotated[str, Field(min_length=1, max_length=120)], ...] = Field(default=(), max_length=8)

    @model_validator(mode="after")
    def validate_preferences(self):
        if len(set(self.priorities)) != len(self.priorities):
            raise ValueError("Повторяющиеся предпочтения")
        for criterion, choice in self.filters.items():
            limit = FILTER_LIMITS.get(criterion)
            if limit is None and choice.value is not None:
                raise ValueError(f"{criterion}: числовое значение не применяется")
            if limit is not None and (choice.value is None or not 1 <= choice.value <= limit):
                raise ValueError(f"{criterion}: укажите значение от 1 до {limit}")
        return self


class MemoryConfiguration(BaseModel):
    storage_gb: int = Field(gt=0)
    ram_gb: int | None = Field(default=None, gt=0)


class Candidate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    model_id: str
    offer_id: str
    name: str
    sku: str
    storage_gb: int = Field(gt=0)
    ram_gb: int | None = Field(default=None, gt=0)
    configurations: list[MemoryConfiguration] = Field(default_factory=list)
    region: str
    nfc_payment: bool | None = None
    updates_until: date | None = None
    price_rub: Decimal = Field(ge=0)
    delivery_rub: Decimal = Field(ge=0)
    in_stock: bool = True
    warranty: Literal["official", "store", "unknown"] = "unknown"
    is_demo: bool = True
    price_reference: Literal["ozon", "ozon_listing", "market_listing", "unverified"] | None = None
    price_checked_on: date | None = None
    is_active: bool = True
    source_url: str | None = None
    checked_on: date | None = None
    # Scores are manually sourced scenario assessments, NOT derived from mAh or MP.
    camera: int | None = Field(None, ge=0, le=5)
    battery: int | None = Field(None, ge=0, le=5)
    performance: int | None = Field(None, ge=0, le=5)
    specs: PhoneSpecs = Field(default_factory=PhoneSpecs)

    @model_validator(mode="after")
    def validate_market_reference(self):
        if self.price_reference in {"ozon", "ozon_listing", "market_listing"} and (
            self.price_checked_on is None or self.price_rub <= 0 or self.is_demo or not self.in_stock
        ):
            raise ValueError("Для рыночной цены нужны сумма, дата и доступная модификация")
        return self

    @property
    def total_rub(self) -> Decimal:
        return self.price_rub + self.delivery_rub


class RequestMatch(BaseModel):
    label: str
    value: str
    source_url: str | None = Field(default=None, pattern=r"^https://[^\s]+$")


class EditionResult(BaseModel):
    candidate: Candidate
    request_matches: list[RequestMatch] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)


class SelectionItem(BaseModel):
    rank: int = Field(ge=1, le=PHOTO_VIDEO_RESULT_LIMIT)
    score: int
    candidate: Candidate
    explanation: list[str]
    request_matches: list[RequestMatch] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    editions: list[EditionResult] = Field(default_factory=list)


class Selection(BaseModel):
    id: str
    profile: Profile
    status: Literal["found", "empty"]
    items: list[SelectionItem] = Field(max_length=PHOTO_VIDEO_RESULT_LIMIT)
    relax_hint: str | None = None

    @model_validator(mode="after")
    def invariants(self):
        if not self.profile.confirmed:
            raise ValueError("Профиль не подтверждён")
        if (self.status == "found") != bool(self.items):
            raise ValueError("Статус не согласован с позициями")
        if not self.items and not self.relax_hint:
            raise ValueError("Нет пояснения пустого результата")
        if len({x.candidate.model_id for x in self.items}) != len(self.items):
            raise ValueError("Повтор модели")
        if [x.rank for x in self.items] != list(range(1, len(self.items) + 1)):
            raise ValueError("Неверные ранги")
        budget = self.profile.budget_rub
        if budget is not None and any(x.candidate.total_rub > budget for x in self.items):
            raise ValueError("Нарушен бюджет")
        return self


class Alternative(BaseModel):
    candidate: Candidate
    mismatches: list[str] = Field(min_length=1)


class AlternativeResults(BaseModel):
    items: list[Alternative] = Field(max_length=3)


class ImportRow(BaseModel):
    row_number: int
    status: Literal["accepted", "rejected"]
    reason: str | None = None


class ImportReport(BaseModel):
    id: str
    status: Literal["uploaded", "processing", "completed", "failed"]
    accepted_count: int = 0
    rejected_count: int = 0
    rows: list[ImportRow] = Field(default_factory=list)
