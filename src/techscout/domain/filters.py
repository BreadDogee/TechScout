from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


Score = Annotated[int, Field(ge=0, le=5)]
Watts = Annotated[int, Field(ge=0, le=500)]
Segment = Literal["ultra_flagship", "flagship", "sub_flagship", "budget"]


class PhoneSpecs(BaseModel):
    """Optional catalog facts shared by offers for the same model."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    telephoto: Score | None = None
    ultrawide: Score | None = None
    main_camera: Score | None = None
    front_camera: Score | None = None
    front_camera_details: Annotated[str, Field(max_length=240)] | None = None
    front_camera_source_url: Annotated[str, Field(pattern=r"^https://[^\s]+$")] | None = None
    telephoto_details: Annotated[str, Field(max_length=240)] | None = None
    telephoto_source_url: Annotated[str, Field(pattern=r"^https://[^\s]+$")] | None = None
    endurance: Score | None = None
    durability: Score | None = None
    speed: Score | None = None
    ram_management: Score | None = None
    os_responsiveness: Score | None = None
    thermal_stability: Score | None = None
    speakers: Score | None = None
    screen_inches: Annotated[float, Field(gt=0, le=20)] | None = None
    pwm_modulation_pct: Annotated[float, Field(ge=0, le=100)] | None = None
    pwm_hz: Annotated[int, Field(gt=0)] | None = None
    pwm_note: Annotated[str, Field(max_length=240)] | None = None
    pwm_source_url: Annotated[str, Field(pattern=r"^https://[^\s]+$")] | None = None
    photo_note: Annotated[str, Field(max_length=240)] | None = None
    photo_quality: Annotated[int, Field(ge=0, le=100)] | None = None
    video_note: Annotated[str, Field(max_length=240)] | None = None
    video_quality: Score | None = None
    sustained_performance_pct: Annotated[float, Field(ge=0, le=100)] | None = None
    stress_test_source_url: Annotated[str, Field(pattern=r"^https://[^\s]+$")] | None = None
    cpu_throttle_pct: Annotated[float, Field(ge=0, le=100)] | None = None
    cpu_test_source_url: Annotated[str, Field(pattern=r"^https://[^\s]+$")] | None = None
    thermal_test_note: Annotated[str, Field(max_length=240)] | None = None
    thermal_test_source_url: Annotated[str, Field(pattern=r"^https://[^\s]+$")] | None = None
    form_factor: Literal["flip", "book"] | None = None
    active_cooling: bool | None = None
    active_cooling_source_url: Annotated[str, Field(pattern=r"^https://[^\s]+$")] | None = None
    infrared: bool | None = None
    lidar: bool | None = None
    wired_watts: Watts | None = None
    wireless_charging: bool | None = None
    wireless_watts: Watts | None = None
    reverse_charging: bool | None = None
    esim: bool | None = None
    fingerprint: bool | None = None
    os: Literal["ios", "android", "other"] | None = None
    os_skin: Annotated[str, Field(min_length=1, max_length=50)] | None = None
    image_url: Annotated[str, Field(pattern=r"^https://nanoreview\.net/common/images/phone/[a-zA-Z0-9._%@-]+$")] | None = None
    antutu_11: Annotated[int, Field(gt=0)] | None = None
    geekbench_6_single: Annotated[int, Field(gt=0)] | None = None
    geekbench_6_multi: Annotated[int, Field(gt=0)] | None = None
    support_policy_url: Annotated[str, Field(pattern=r"^https://[^\s]+$")] | None = None
    support_notes: Annotated[str, Field(max_length=180)] | None = None
    chipset: str | None = None
    battery_type: str | None = None
    battery_mah: Annotated[int, Field(gt=0)] | None = None
    endurance_minutes: Annotated[int, Field(gt=0)] | None = None
    wifi_endurance_minutes: Annotated[int, Field(gt=0)] | None = None
    wifi_endurance_source: Annotated[str, Field(pattern=r"^https://(?:www\.)?notebookcheck\.net/[^\s]+$")] | None = None
    camera_rating: Annotated[int, Field(ge=0, le=100)] | None = None
    camera_rating_estimated: bool | None = None
    peak_hdr_nits: Annotated[int, Field(gt=0)] | None = None
    ultrawide_details: str | None = None
    os_update_years: Annotated[int, Field(gt=0)] | None = None
    os_update_generations: Annotated[int, Field(gt=0)] | None = None
    security_update_years: Annotated[int, Field(gt=0)] | None = None
    segment: Segment | None = None

    @property
    def has_wireless_charging(self) -> bool | None:
        if self.wireless_watts is None:
            return self.wireless_charging
        supported = self.wireless_watts > 0
        if self.wireless_charging is not None and self.wireless_charging != supported:
            return None
        return supported


class Criterion(StrEnum):
    NFC = "nfc"
    TELEPHOTO = "telephoto"
    ULTRAWIDE = "ultrawide"
    MAIN_CAMERA = "main_camera"
    FRONT_CAMERA = "front_camera"
    ENDURANCE = "endurance"
    DURABILITY = "durability"
    SPEED = "speed"
    SCREEN_COMPACT = "screen_compact"
    SCREEN_MEDIUM = "screen_medium"
    SCREEN_LARGE = "screen_large"
    SCREEN_EXTRA_LARGE = "screen_extra_large"
    PWM = "low_pwm"
    INFRARED = "infrared"
    LIDAR = "lidar"
    RAM = "ram_management"
    OS_SPEED = "os_responsiveness"
    SUPPORT = "support_years"
    WIRED = "wired_watts"
    THERMALS = "thermal_stability"
    WIRELESS = "wireless_charging"
    WIRELESS_WATTS = "wireless_watts"
    REVERSE = "reverse_charging"
    SPEAKERS = "speakers"
    ESIM = "esim"
    GLOBAL = "global"
    IOS = "ios"
    ULTRA_FLAGSHIP = "ultra_flagship"
    FLAGSHIP = "flagship"
    SUB_FLAGSHIP = "sub_flagship"
    BUDGET = "budget"
    FINGERPRINT = "fingerprint"


class FilterChoice(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    mode: Literal["require", "exclude"]
    value: int | None = None


CATALOG_FACTS = (set(PhoneSpecs.model_fields) - {
    "image_url", "support_policy_url", "support_notes", "active_cooling_source_url",
    "stress_test_source_url", "cpu_test_source_url", "thermal_test_note", "thermal_test_source_url",
    "front_camera_source_url", "telephoto_source_url", "pwm_source_url",
}) | {"ram_gb", "storage_gb", "region", "nfc_payment"}


class FactConstraint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    fact: str
    label: str = Field(min_length=1, max_length=100)
    operator: Literal["equals", "not_equals", "contains", "min", "max"]
    value: str | int | float | bool

    @model_validator(mode="after")
    def valid_constraint(self):
        if self.fact not in CATALOG_FACTS:
            raise ValueError(f"Unknown catalog fact: {self.fact}")
        if self.operator in {"min", "max"} and type(self.value) not in {int, float}:
            raise ValueError("Numeric limits require numbers")
        return self


FILTER_LIMITS = {
    Criterion.SUPPORT: 10,
    Criterion.WIRED: 500,
    Criterion.WIRELESS_WATTS: 500,
}

SCORE_LABELS = {
    Criterion.TELEPHOTO: "Телеобъектив",
    Criterion.ULTRAWIDE: "Сверхширокоугольная камера",
    Criterion.MAIN_CAMERA: "Основная камера",
    Criterion.FRONT_CAMERA: "Фронтальная камера",
    Criterion.ENDURANCE: "Автономность",
    Criterion.DURABILITY: "Прочность корпуса и дисплея",
    Criterion.SPEED: "Производительность",
    Criterion.RAM: "Управление ОЗУ",
    Criterion.OS_SPEED: "Быстродействие ОС",
    Criterion.THERMALS: "Устойчивость к нагреву и троттлингу",
    Criterion.SPEAKERS: "Звук динамиков",
}

FEATURE_LABELS = {
    Criterion.NFC: "Оплата по NFC",
    Criterion.INFRARED: "ИК-порт",
    Criterion.LIDAR: "LiDAR",
    Criterion.WIRELESS: "Беспроводная зарядка",
    Criterion.REVERSE: "Реверсивная зарядка",
    Criterion.ESIM: "eSIM",
    Criterion.GLOBAL: "Глобальная версия",
    Criterion.IOS: "iOS",
    Criterion.FINGERPRINT: "Сканер отпечатка",
}

SCREEN_BANDS = {
    Criterion.SCREEN_COMPACT: (0, 6.3, "Экран меньше 6,3″"),
    Criterion.SCREEN_MEDIUM: (6.3, 6.6, "Экран от 6,3″ до 6,6″"),
    Criterion.SCREEN_LARGE: (6.6, 6.8, "Экран от 6,6″ до 6,8″"),
    Criterion.SCREEN_EXTRA_LARGE: (6.8, 21, "Экран от 6,8″"),
}
SEGMENTS = {
    Criterion.ULTRA_FLAGSHIP: "Ультрафлагман",
    Criterion.FLAGSHIP: "Флагман",
    Criterion.SUB_FLAGSHIP: "Субфлагман",
    Criterion.BUDGET: "Бюджетный",
}


def support_target(today: date, years: int) -> date:
    try:
        return today.replace(year=today.year + years)
    except ValueError:
        return today.replace(year=today.year + years, day=28)
