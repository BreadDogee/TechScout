from datetime import date
import pytest
from techscout.domain.models import Candidate, Profile
from techscout.domain.ranking import check_filter, eligible, nearest_candidates, rank_candidates
from techscout.domain.filters import Criterion, FilterChoice
from techscout.adapters.memory import MemoryRepository
from techscout.services.selection import SelectionService
from techscout.domain.errors import IdempotencyConflict, ProfileNotConfirmed
from pydantic import ValidationError


def candidate(**kwargs):
    data = dict(model_id="m1", offer_id="o1", name="Test", sku="s1", storage_gb=128,
                region="global", nfc_payment=True, price_rub=100, delivery_rub=10,
                updates_until=date(2030, 1, 1))
    data.update(kwargs)
    return Candidate(**data)


@pytest.mark.parametrize("change,expected", [({}, True), ({"delivery_rub": 11}, False),
    ({"nfc_payment": None}, False), ({"nfc_payment": False}, False), ({"in_stock": False}, False),
    ({"is_active": False}, False), ({"storage_gb": 64}, False), ({"updates_until": None}, False),
    ({"updates_until": date(2027, 12, 31)}, False)])
def test_hard_constraints(change, expected):
    p = Profile(budget_rub=110, nfc_required=True, min_storage_gb=128, years=2, confirmed=True)
    assert eligible(candidate(**change), p, date(2026, 1, 1)) is expected


def test_rank_deduplicates_and_limits():
    offers = [candidate(model_id=f"m{i}", offer_id=f"o{i}", name=f"Test {i}") for i in range(5)]
    offers += [candidate(offer_id="second", name="Test 1", price_rub=90)]
    result = rank_candidates(offers, Profile(budget_rub=110, confirmed=True), date(2026, 1, 1))
    assert len(result) == 3
    assert len({x.candidate.model_id for x in result}) == 3
    assert result[0].candidate.offer_id == "second"


def test_high_performance_prefers_measured_stability_and_rejects_severe_drop():
    url = "https://example.org/stress"
    stable = candidate(model_id="stable", offer_id="stable", name="Stable",
                       specs={"antutu_11": 3_900_000, "sustained_performance_pct": 86,
                              "stress_test_source_url": url})
    peak_only = candidate(model_id="peak", offer_id="peak", name="Peak", specs={"antutu_11": 4_900_000})
    drops = candidate(model_id="drops", offer_id="drops", name="Drops",
                      specs={"antutu_11": 5_000_000, "sustained_performance_pct": 51.4, "stress_test_source_url": url})
    profile = Profile(budget_rub=None, confirmed=True, filters={"speed": {"mode": "require"}})
    ranked = rank_candidates([peak_only, drops, stable], profile, date(2026, 12, 4))
    assert [item.candidate.model_id for item in ranked] == ["stable", "peak"]
    assert ranked[0].request_matches[0].source_url == url
    assert "длительной нагрузке" in ranked[1].tradeoffs[0]


def test_filter_evidence_keeps_camera_source_and_drops_unverified_sibling():
    url = "https://example.org/vivo"
    strong = candidate(name="Vivo X200 Ultra", region="cn",
                       specs={"telephoto": 5, "telephoto_details": "200 Мп с OIS", "telephoto_source_url": url})
    sibling = candidate(model_id="gl", offer_id="gl", name=strong.name, region="global")
    profile = Profile(budget_rub=None, confirmed=True, filters={"telephoto": {"mode": "require"}})
    item, = rank_candidates([sibling, strong], profile, date(2026, 12, 4))
    assert item.request_matches[0].value == "200 Мп с OIS"
    assert item.request_matches[0].source_url == url
    assert item.editions == []


def test_front_camera_ranks_quality_and_keeps_matches_beyond_five_cards():
    phones = [candidate(model_id=str(i), offer_id=str(i), name=f"Phone {i}", price_rub=i + 1,
                        specs={"front_camera": 4}) for i in range(7)]
    best = candidate(model_id="tested", offer_id="tested", name="Best selfie", price_rub=200,
                     specs={"front_camera": 5})
    profile = Profile(budget_rub=None, confirmed=True, filters={"front_camera": {"mode": "require"}})
    ranked = rank_candidates([*phones, best], profile, date(2026, 12, 4))
    assert len(ranked) == 8
    assert ranked[0].candidate.name == "Best selfie"
    assert ranked[-1].candidate.name == "Phone 6"


@pytest.mark.parametrize(("specs", "supported"), [
    ({"wireless_watts": 50}, True),
    ({"wireless_charging": False}, False),
    ({"wireless_charging": True}, True),
    ({"wireless_charging": False, "wireless_watts": 50}, None),
    ({}, None),
])
def test_wireless_charge_presence_uses_watts_without_treating_unknown_as_no(specs, supported):
    row = candidate(specs=specs)
    choice = FilterChoice(mode="require")
    assert check_filter(row, Criterion.WIRELESS, choice, date(2026, 12, 4))[0] is supported


def test_korean_version_is_excluded_from_rankings_and_editions():
    korean = candidate(model_id="kr", offer_id="kr", region="kr", price_rub=70)
    global_edition = candidate()
    profile = Profile(budget_rub=120, confirmed=True)
    today = date(2026, 12, 2)
    ranked = rank_candidates([korean, global_edition], profile, today)
    assert [item.candidate.region for item in ranked] == ["global"]
    assert ranked[0].editions == []
    assert nearest_candidates([korean], profile, today) == []


def test_photo_video_keeps_contenders_past_first_five_and_switchable_edition_with_budget_note():
    specs = {"photo_note": "Основной сенсор", "video_note": "4K Log", "photo_quality": 98, "video_quality": 5}
    primary = candidate(model_id="cn", offer_id="cn", region="cn", specs=specs)
    global_edition = candidate(model_id="gl", offer_id="gl", region="global", price_rub=200,
                               specs={**specs, "battery_mah": 8000})
    rivals = [candidate(model_id=f"r{i}", offer_id=f"o{i}", name=f"Rival {i}",
                        specs={**specs, "photo_note": f"Объектив {i}", "photo_quality": 90})
              for i in range(10)]
    result = rank_candidates([*rivals, primary, global_edition],
                             Profile(budget_rub=120, scenario="photo_video", confirmed=True), date(2026, 12, 1))
    assert len(result) == 9
    assert result[0].candidate.region == "cn"
    assert result[0].editions[0].candidate.specs.battery_mah == 8000
    assert "дороже" in result[0].editions[0].tradeoffs[0]
    assert [match.label for match in result[0].request_matches] == ["Фото", "Видео"]


@pytest.mark.asyncio
async def test_empty_and_idempotency():
    service = SelectionService(MemoryRepository([candidate()]))
    p = Profile(budget_rub=50, confirmed=True)
    first, created = await service.create(p, "same")
    assert created and first.status == "empty" and first.relax_hint
    second, created = await service.create(p, "same")
    assert not created and first == second
    with pytest.raises(IdempotencyConflict):
        await service.create(Profile(budget_rub=60, confirmed=True), "same")


@pytest.mark.asyncio
async def test_confirmation_required():
    with pytest.raises(ProfileNotConfirmed):
        await SelectionService(MemoryRepository()).create(Profile(budget_rub=100))


def test_unlimited_nearest_prefers_premium_over_cheapest_for_equal_mismatches():
    ultra = candidate(model_id="ultra", price_rub=85_000, specs={"segment": "ultra_flagship"})
    budget = candidate(model_id="budget", price_rub=25_000, specs={"segment": "budget", "ultrawide": 1})
    filters = {"ultrawide": {"mode": "require"}}
    profile = Profile.model_validate({"budget_rub": None, "filters": filters})
    result = nearest_candidates([budget, ultra], profile, date(2026, 12, 1))
    assert [item.candidate.model_id for item in result] == ["ultra", "budget"]


def test_autonomy_priority_and_balanced_search_use_measured_quality_before_tier():
    def phone(model_id, name, tier, minutes, camera_rating):
        return candidate(model_id=model_id, name=name, specs={
            "segment": tier, "endurance_minutes": minutes, "camera_rating": camera_rating,
        })

    short = phone("ultra", "Short Ultra", "ultra_flagship", 2000, 98)
    long = phone("pro", "Long Pro", "flagship", 2600, 94)
    other_edition = phone("pro-global", "Long Pro", "flagship", 2600, 94)
    unknown = phone("unknown", "Unmeasured", "ultra_flagship", None, 100)
    today = date(2026, 12, 1)
    base = {"budget_rub": None, "confirmed": True, "filters": {"endurance": {"mode": "require"}}}
    for priorities in (["battery"], ["camera", "battery"]):
        profile = Profile.model_validate({**base, "priorities": priorities})
        items = rank_candidates([short, other_edition, long, unknown], profile, today)
        assert [item.candidate.model_id for item in items[:2]] == ["pro", "ultra"]
        assert all(item.candidate.model_id != "unknown" for item in items)


def test_text_facts_match_verified_catalog_data_and_keep_unpriced_global_when_unlimited():
    specs = {"battery_type": "silicon_carbon", "ultrawide": 4,
             "ultrawide_details": "50 Мп · Sony LYT-818 · 1/1.28″"}
    global_edition = candidate(model_id="global", specs=specs, price_rub=0, in_stock=False,
                               price_reference="unverified")
    unknown = candidate(model_id="unknown", specs={"ultrawide": 4})
    raw = {"confirmed": True, "filters": {"ultrawide": {"mode": "require"}}, "fact_filters": [
        {"fact": "battery_type", "label": "Тип аккумулятора", "operator": "equals", "value": "silicon_carbon"},
    ]}
    today = date(2026, 12, 1)
    unlimited = Profile.model_validate({**raw, "budget_rub": None})
    result = rank_candidates([global_edition, unknown], unlimited, today)
    assert [item.candidate.model_id for item in result] == ["global"]
    assert [match.value for match in result[0].request_matches] == [
        "Кремний-углеродный (Si/C)", "50 Мп · Sony LYT-818 · 1/1.28″",
    ]
    assert rank_candidates([global_edition, unknown], Profile.model_validate({**raw, "budget_rub": 100000}), today) == []


@pytest.mark.parametrize(
    "specs,mode,expected",
    [({"os": "android"}, "exclude", True), ({"os": "ios"}, "exclude", False),
     ({}, "exclude", False), ({}, "require", False), ({"os": "ios"}, "require", True)],
)
def test_ios_filter_distinguishes_known_no_and_unknown(specs, mode, expected):
    profile = Profile.model_validate({"budget_rub": 110, "filters": {"ios": {"mode": mode}}})
    assert eligible(candidate(specs=specs), profile, date(2026, 1, 1)) is expected


def test_screen_and_segment_alternatives_still_respect_exclusions_and_thresholds():
    profile = Profile.model_validate({
        "budget_rub": 110,
        "filters": {
            "screen_compact": {"mode": "require"},
            "screen_extra_large": {"mode": "require"},
            "flagship": {"mode": "require"},
            "sub_flagship": {"mode": "require"},
            "esim": {"mode": "exclude"},
            "wired_watts": {"mode": "require", "value": 65},
        },
    })
    specs = {"screen_inches": 6.82, "segment": "sub_flagship", "esim": False, "wired_watts": 65}
    today = date(2026, 1, 1)
    assert eligible(candidate(specs=specs), profile, today)
    assert not eligible(candidate(specs={**specs, "wired_watts": 64}), profile, today)
    assert not eligible(candidate(specs={**specs, "esim": True}), profile, today)
    assert not eligible(candidate(specs={**specs, "screen_inches": 6.79}), profile, today)
    assert not eligible(candidate(specs={**specs, "segment": "budget"}), profile, today)
    with pytest.raises(ValidationError):
        Profile.model_validate({"budget_rub": 110, "filters": {"wired_watts": {"mode": "require"}}})


@pytest.mark.asyncio
async def test_filter_order_does_not_change_idempotency():
    service = SelectionService(MemoryRepository())
    filters = {"nfc": {"mode": "require"}, "ios": {"mode": "exclude"}}
    profile_data = {"budget_rub": 110, "confirmed": True}
    first, _ = await service.create(Profile.model_validate({**profile_data, "filters": filters}), "same")
    reordered = dict(reversed(list(filters.items())))
    second, created = await service.create(Profile.model_validate({**profile_data, "filters": reordered}), "same")
    assert not created and second == first


def test_nearest_keeps_exclusions_and_names_the_mismatch():
    profile = Profile.model_validate({"budget_rub": 110, "confirmed": True, "filters": {
        "ios": {"mode": "exclude"},
        "os_responsiveness": {"mode": "require"},
        "telephoto": {"mode": "require"},
    }})
    vivo = candidate(model_id="vivo", price_rub=125, specs={"os": "android", "os_skin": "OriginOS 6", "telephoto": 5})
    redmi = candidate(model_id="redmi", specs={"os": "android", "os_skin": "HyperOS 3", "telephoto": 0})
    iphone = candidate(model_id="apple", specs={"os": "ios", "os_skin": "iOS 27", "telephoto": 5})
    assert not rank_candidates([vivo, redmi, iphone], profile, date(2026, 12, 1))
    result = nearest_candidates([vivo, redmi, iphone], profile, date(2026, 12, 1))
    assert [item.candidate.model_id for item in result] == ["vivo", "redmi"]
    assert result[0].mismatches == ["Выше бюджета на 25 ₽."]
    assert any("Быстродействие ОС" in reason for reason in result[1].mismatches)


@pytest.mark.parametrize("shell,eligible_for_ram", [("OriginOS 6", True), ("ColorOS 16", False)])
def test_shell_specific_memory_policy(shell, eligible_for_ram):
    mobile = candidate(specs={"os": "android", "os_skin": shell, "ram_management": 5})
    fast = Profile.model_validate({"budget_rub": 110, "filters": {"os_responsiveness": {"mode": "require"}}})
    memory = Profile.model_validate({"budget_rub": 110, "filters": {"ram_management": {"mode": "require"}}})
    assert eligible(mobile, fast, date(2026, 12, 1))
    assert eligible(mobile, memory, date(2026, 12, 1)) is eligible_for_ram


def test_premium_budget_does_not_pad_results_and_respects_an_explicit_tier():
    premium = candidate(model_id="pro", price_rub=70_000, specs={"segment": "flagship"})
    cheaper = candidate(model_id="sub", price_rub=50_000, specs={"segment": "sub_flagship"})
    missing_price = candidate(model_id="ultra", price_rub=0, in_stock=False, price_reference="unverified",
                              storage_gb=1024, specs={"segment": "ultra_flagship"})
    devices = [premium, cheaper, missing_price]
    profile = Profile(budget_rub=100_000, confirmed=True)
    today = date(2026, 12, 1)
    assert [item.candidate.model_id for item in rank_candidates(devices, profile, today)] == ["pro"]
    explicit = Profile.model_validate({"budget_rub": 100_000, "filters": {"sub_flagship": {"mode": "require"}}})
    assert [item.candidate.model_id for item in rank_candidates(devices, explicit, today)] == ["sub"]
    high_storage = Profile(budget_rub=100_000, min_storage_gb=1024)
    closest = nearest_candidates(devices, high_storage, today)
    assert closest[0].candidate.model_id == "ultra"
    assert "цена этой модификации не подтверждена" in closest[0].mismatches[0]
