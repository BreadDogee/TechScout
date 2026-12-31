"""FR-03 and FR-04. Check the externally visible matches and rejection reasons."""

from datetime import date

import pytest

from techscout.domain.models import Candidate, Profile
from techscout.domain.ranking import eligible, nearest_candidates, rank_candidates


TODAY = date(2028, 2, 29)
SOURCE = "https://example.org/test"


def offer(model="a", **change):
    fields = dict(
        model_id=model,
        offer_id=model,
        name=model,
        sku=model,
        storage_gb=128,
        region="global",
        price_rub=29000,
        delivery_rub=1000,
    )
    return Candidate(**(fields | change))


def profile(**change):
    return Profile(**({"budget_rub": 30000, "confirmed": True} | change))


@pytest.mark.parametrize(
    ("until", "expected"),
    [
        (date(2029, 2, 27), False),
        (date(2029, 2, 28), True),
        (date(2029, 3, 1), True),
        (None, False),
    ],
)
def test_support_contract_includes_last_day_after_leap_day(until, expected):
    row = offer(updates_until=until)
    assert eligible(row, profile(years=1), TODAY) is expected
    assert (
        eligible(row, profile(filters={"support_years": {"mode": "require", "value": 1}}), TODAY) is expected
    )


@pytest.mark.parametrize(
    ("enabled", "region", "stock", "expected"),
    [
        (True, "global", True, True),
        (True, "cn", False, False),
        (False, "global", False, False),
        (False, "cn", True, False),
    ],
)
def test_pairwise_visibility_region_and_availability(enabled, region, stock, expected):
    row = offer(is_active=enabled, region=region, in_stock=stock)
    assert eligible(row, profile(), TODAY) is expected


@pytest.mark.parametrize(
    ("criterion", "fact", "value", "limit", "supported"),
    [
        ("low_pwm", "pwm_modulation_pct", 9.9, None, True),
        ("low_pwm", "pwm_modulation_pct", 10, None, True),
        ("low_pwm", "pwm_modulation_pct", 10.1, None, False),
        ("low_pwm", "pwm_hz", 1440, None, None),
        ("wireless_watts", "wireless_charging", False, 50, False),
        ("wireless_watts", "wireless_charging", True, 50, None),
        ("wireless_watts", "wireless_watts", 49, 50, False),
        ("wireless_watts", "wireless_watts", 50, 50, True),
        ("wireless_watts", "wireless_watts", 51, 50, True),
        ("front_camera", "front_camera", 3, None, False),
        ("front_camera", "front_camera", 4, None, True),
        ("front_camera", "front_camera", 5, None, True),
        ("front_camera", "front_camera", None, None, None),
        ("nfc", "nfc_payment", None, None, None),
        ("nfc", "nfc_payment", False, None, False),
        ("nfc", "nfc_payment", True, None, True),
        ("global", "region", "unknown", None, None),
        ("global", "region", "global", None, True),
        ("global", "region", "cn", None, False),
    ],
)
def test_unknown_never_proves_either_side_of_a_filter(criterion, fact, value, limit, supported):
    data = {fact: value}
    row = offer(**data) if fact in ("nfc_payment", "region") else offer(specs=data)
    for mode, expected in [("require", supported is True), ("exclude", supported is False)]:
        p = profile(filters={criterion: {"mode": mode, "value": limit}})
        assert eligible(row, p, TODAY) is expected, mode


@pytest.mark.parametrize(
    ("fact", "operator", "value", "specs", "result"),
    [
        ("wireless_charging", "equals", True, {"wireless_watts": 20}, "Есть"),
        ("wireless_watts", "max", 5, {"wireless_charging": False}, "0 Вт"),
        ("chipset", "contains", "ЁЖ", {"chipset": "Тест Еж"}, "Тест Еж"),
        ("endurance_minutes", "min", 1985, {"endurance_minutes": 1985}, "33 ч 05 мин"),
        (
            "camera_rating",
            "min",
            80,
            {"camera_rating": 81, "camera_rating_estimated": True},
            "предварительно",
        ),
        ("battery_mah", "min", 5000, {"battery_mah": 5000}, "5000 мА·ч"),
    ],
)
def test_match_displays_the_actual_value_and_unit(fact, operator, value, specs, result):
    constraint = {"fact": fact, "operator": operator, "value": value, "label": "Проверка"}
    (item,) = rank_candidates([offer(specs=specs)], profile(fact_filters=[constraint]), TODAY)
    assert result in item.request_matches[0].value


def test_zero_score_is_not_treated_as_missing_and_needs_a_source():
    verified = offer(camera=0, source_url=SOURCE, checked_on=TODAY)
    unknown = offer("b", camera=5)
    first, second = rank_candidates([unknown, verified], profile(priorities=["camera"]), TODAY)
    assert first.candidate == verified
    assert "0/5" in " ".join(first.explanation)
    assert "проверенной оценки нет" in " ".join(second.explanation)


def test_closest_alternative_cannot_violate_a_hard_exclusion():
    rules = [{"fact": "chipset", "operator": "not_equals", "value": "Other", "label": "Процессор"}]
    p = profile(filters={"ios": {"mode": "exclude"}}, fact_filters=rules)
    rows = [
        offer("ios", price_rub=31000, specs={"os": "ios", "chipset": "X"}),
        offer("other", price_rub=31000, specs={"os": "android", "chipset": "Other"}),
        offer("allowed", price_rub="29000.01", specs={"os": "android", "chipset": "X"}),
    ]
    (result,) = nearest_candidates(rows, p, TODAY)
    assert result.candidate.model_id == "allowed"
    assert "0,01 ₽" in result.mismatches[0]


def test_alternative_lists_missing_facts_separately():
    p = profile(
        years=2,
        nfc_required=True,
        filters={
            "screen_medium": {"mode": "require"},
            "screen_large": {"mode": "require"},
            "esim": {"mode": "require"},
        },
        fact_filters=[{"fact": "battery_mah", "value": 5000, "operator": "min", "label": "Батарея"}],
        unverified_requests=["Защита от пыли"],
    )
    (result,) = nearest_candidates([offer()], p, TODAY)
    labels = " ".join(result.mismatches)
    for name in ["Батарея", "Защита от пыли", "NFC", "обновлений", "eSIM", "Диагональ"]:
        assert name in labels


def test_shortlist_keeps_an_affordable_alternative_without_promoting_it_to_a_match():
    expensive = [offer(str(i), price_rub=30000 + i, nfc_payment=True, storage_gb=256) for i in range(3)]
    affordable = offer("affordable", storage_gb=128, nfc_payment=False)
    p = profile(min_storage_gb=256, nfc_required=True)
    assert rank_candidates([*expensive, affordable], p, TODAY) == []
    alternatives = nearest_candidates([*expensive, affordable], p, TODAY)
    assert len(alternatives) == 3
    assert alternatives[-1].candidate == affordable
    assert len(alternatives[-1].mismatches) == 2


@pytest.mark.parametrize(
    ("scenario", "specs", "match", "warning"),
    [
        ("photo", {"photo_note": "Хорошая детализация"}, "детализация", None),
        ("main_camera", {"main_camera": 4, "photo_note": "Оптика"}, "Оптика", None),
        ("video", {"video_quality": 3, "video_note": "Плохой звук"}, None, "Плохой звук"),
        ("photo_video", {"video_quality": 5, "video_note": "4K"}, "4K", "не хватает"),
        ("compact", {"screen_inches": 6.4}, "6,4″", None),
        ("flip", {"form_factor": "flip"}, "Раскладушка", None),
        ("foldable", {"form_factor": "book"}, "Книжка", None),
        ("ram", {"os_skin": "OriginOS 6"}, "OriginOS 6", "удержания"),
        ("os_speed", {"os_skin": "ColorOS"}, "ColorOS", "отдельно не измерялась"),
        ("pwm", {"pwm_hz": 1200, "pwm_note": "Нет замера"}, "1200", "Нет замера"),
        ("pwm", {"pwm_modulation_pct": 7.5, "pwm_source_url": SOURCE}, "7,5%", None),
        ("balance", {"wifi_endurance_minutes": 800, "photo_note": "Оптика"}, "Оптика", None),
        (
            "gaming_general",
            {"speed": 5, "thermal_stability": 4, "active_cooling": False, "chipset": "X"},
            "X",
            "Пассивное",
        ),
        (
            "sustained",
            {"cpu_throttle_pct": 98.5, "cpu_test_source_url": SOURCE, "thermal_test_note": "Замер"},
            "98,5%",
            None,
        ),
    ],
)
def test_scenario_evidence_distinguishes_facts_and_caveats(scenario, specs, match, warning):
    (item,) = rank_candidates([offer(specs=specs)], profile(scenario=scenario), TODAY)
    assert item.candidate.specs == offer(specs=specs).specs
    if match:
        assert any(match in fact.value for fact in item.request_matches)
    if warning:
        assert any(warning in line for line in item.tradeoffs)
    if SOURCE in specs.values():
        assert any(fact.source_url == SOURCE for fact in item.request_matches)


def test_throttling_claim_requires_test_source_and_both_chips_to_sustain_performance():
    good = offer(specs={"cpu_throttle_pct": 100, "cpu_test_source_url": SOURCE})
    no_source = offer("unknown", specs={"cpu_throttle_pct": 100})
    drops = offer(
        "drops",
        specs={"cpu_throttle_pct": 100, "cpu_test_source_url": SOURCE, "sustained_performance_pct": 99},
    )
    (result,) = rank_candidates([no_source, drops, good], profile(scenario="no_throttle"), TODAY)
    assert result.candidate == good
    assert result.request_matches[0].source_url == SOURCE
