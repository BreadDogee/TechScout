import pytest

from techscout.adapters.openrouter import ProfileInterpreter
from techscout.adapters.scenarios import normalize_scenario, simple_scenario
from techscout.domain.errors import ClarificationRequired
from techscout.domain.filters import PhoneSpecs
from techscout.domain.models import Candidate, Profile
from techscout.domain.ranking import rank_candidates
from datetime import date


@pytest.mark.parametrize(("query", "scenario"), [
    ("хорошая основа", "main_camera"),
    ("игровой телефон", "gaming"),
    ("смартфон для игр", "gaming_general"),
    ("лучшая реализация процессора, чтоб не троттлил", "sustained"),
    ("без троттлинга", "no_throttle"),
    ("лучшая раскладушка", "flip"),
    ("раскладной телефон", "foldable"),
    ("лучшая фото и видеосъёмка у каких телефонов", "photo_video"),
    ("лидер по фото и видео возможностям", "photo_video"),
    ("лучший баланс", "balance"),
    ("лучший компакт", "compact"),
    ("лучшая по быстродействию ОС", "os_speed"),
    ("работа ОЗУ", "ram"),
    ("лучшие фотовозможности", "photo"),
    ("у кого щас самый маленький ШИМ экрана", "pwm"),
])
def test_short_queries_do_not_inherit_hallucinated_constraints(query, scenario):
    profile = {"filters": {"nfc": {"mode": "require"}}, "unverified_requests": ["лишнее условие"]}
    assert simple_scenario(query) == scenario
    normalize_scenario(profile, query)
    assert profile["scenario"] == scenario
    assert profile["filters"] == {}
    assert profile["unverified_requests"] == []


def test_explicit_constraints_remain():
    profile = {"budget_rub": 50000, "filters": {"ios": {"mode": "exclude"}, "speed": {"mode": "require"}}}
    normalize_scenario(profile, "игровой телефон до 50 000 и без iOS")
    assert profile == {"scenario": "gaming", "budget_rub": 50000, "filters": {"ios": {"mode": "exclude"}},
                       "fact_filters": []}


@pytest.mark.asyncio
async def test_catalog_intents_work_without_ollama_and_preserve_budget():
    parser = ProfileInterpreter("", "")
    sub = await parser.interpret("лучший субфлагман", default_unlimited=True)
    assert sub.scenario == "balance" and set(sub.filters) == {"sub_flagship"}
    assert not sub.unverified_requests
    video = await parser.interpret("лучший видеофлагман до 90к", default_unlimited=True)
    assert video.scenario == "video" and video.budget_rub == 90_000
    assert set(video.filters) == {"flagship", "ultra_flagship"} and not video.unverified_requests
    for query, budget in (("фотофлагман", None), ("лучший фото-флагман до 90к", 90_000)):
        photo = await parser.interpret(query, default_unlimited=True)
        assert photo.scenario == "photo" and photo.budget_rub == budget
        assert set(photo.filters) == {"flagship", "ultra_flagship"}
    flip = await parser.interpret("лучшая раскладушка до 100к", default_unlimited=True)
    assert flip.scenario == "flip" and flip.budget_rub == 100_000


@pytest.mark.asyncio
@pytest.mark.parametrize(("text", "field", "mode", "budget"), [
    ("сильный ширик", "ultrawide", "require", None),
    ("покажи лучший ширик до 90к", "ultrawide", "require", 90_000),
    ("смартфон с беспроводной зарядкой", "wireless_charging", "require", None),
    ("телефон без беспроводной зарядки", "wireless_charging", "exclude", None),
    ("смартфон с реверсивной зарядкой", "reverse_charging", "require", None),
    ("сильный телевик", "telephoto", "require", None),
    ("хорошая фронталка до 100к", "front_camera", "require", 100_000),
    ("высокая производительность", "speed", "require", None),
    ("смартфон с eSIM", "esim", "require", None),
    ("без NFC до 50к", "nfc", "exclude", 50_000),
    ("нужен инфракрасный порт", "infrared", "require", None),
    ("хороший звук из динамиков", "speakers", "require", None),
])
async def test_hardware_intents_work_without_ollama(text, field, mode, budget):
    profile = await ProfileInterpreter("", "").interpret(text, default_unlimited=True)
    assert set(profile.filters) == {field}
    assert profile.filters[field].mode == mode
    assert profile.budget_rub == budget
    assert profile.scenario is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("text", "budget", "filters"), [
    ("лучшая автономность", None, {}),
    ("долгая автономная работа", None, {}),
    ("какой телефон дольше всех держит заряд", None, {}),
    ("хочу смартфон, который долго держит заряд", None, {}),
    ("лучшая автономность до 90к с eSIM и без айфона", 90_000, {"esim": "require", "ios": "exclude"}),
])
async def test_battery_preferences_sort_measured_endurance_without_asking_gemma(text, budget, filters):
    profile = await ProfileInterpreter("", "").interpret(text, default_unlimited=True)
    assert profile.budget_rub == budget
    assert {field: choice.mode for field, choice in profile.filters.items()} == filters
    assert [fact.fact for fact in profile.fact_filters] == ["endurance_minutes"]
    assert not profile.unverified_requests


@pytest.mark.asyncio
async def test_battery_preference_uses_comparable_measured_runtime():
    def phone(name, specs):
        return Candidate(model_id=name, offer_id=name, sku=name, name=name, storage_gb=256, region="global",
                         price_rub=100, delivery_rub=0, specs=specs)

    profile = await ProfileInterpreter("", "").interpret("лучшая автономность", default_unlimited=True)
    rows = [phone("Большая батарея", {"battery_mah": 9000}), phone("30 ч", {"endurance_minutes": 1800}),
            phone("40 ч", {"endurance_minutes": 2400})]
    assert [item.candidate.name for item in rank_candidates(rows, profile, date.today())] == ["40 ч", "30 ч"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("text", "scenario", "budget", "filters"), [
    ("ШИМ", "pwm", None, {}),
    ("низкий ШИМ", "pwm", None, {}),
    ("низкая глубина ШИМ", "pwm", None, {}),
    ("подбери смартфон с минимальным мерцанием дисплея до 90 тыс", "pwm", 90_000, {}),
    ("низкий PWM до 100к, без iOS", "pwm", 100_000, {"ios": "exclude"}),
    ("низкий ШИМ и с беспроводной зарядкой", "pwm", None, {"wireless_charging": "require"}),
    ("лидер по фото и видео возможностям до 80к", "photo_video", 80_000, {}),
    ("смартфон для фото и видео, без айфона", "photo_video", None, {"ios": "exclude"}),
    ("нужен игровой смартфон без беспроводной зарядки до 90к", "gaming", 90_000,
     {"wireless_charging": "exclude"}),
    ("покажи лучшую раскладушку до 100к", "flip", 100_000, {}),
])
async def test_paraphrases_preserve_the_same_scenario_and_explicit_constraints(text, scenario, budget, filters):
    profile = await ProfileInterpreter("", "").interpret(text, default_unlimited=True)
    assert profile.scenario == scenario
    assert profile.budget_rub == budget
    assert {field: choice.mode for field, choice in profile.filters.items()} == filters


@pytest.mark.asyncio
async def test_complex_request_retries_first_clarification_without_discarding_requirements(monkeypatch):
    parser = ProfileInterpreter("", "", ollama_url="http://localhost:11434", ollama_model="gemma")
    responses = iter([
        {"budget_rub": None, "needs_clarification": True},
        {"budget_rub": None, "scenario": "pwm", "min_storage_gb": 512, "filters": {
            "low_pwm": {"mode": "require"},
        }, "fact_filters": [
            {"fact": "pwm_modulation_pct", "label": "Глубина ШИМ", "operator": "max", "value": 15},
        ]},
    ])

    async def complete(*args):
        return next(responses)

    monkeypatch.setattr(parser, "complete", complete)
    profile = await parser.interpret(
        "смартфон с ШИМ до 15%, память от 512 ГБ, без айфона и до 80к", default_unlimited=True,
    )
    assert profile.scenario == "pwm"
    assert profile.budget_rub == 80_000
    assert profile.min_storage_gb == 512
    assert set(profile.filters) == {"ios"}
    assert profile.fact_filters[0].value == 15


@pytest.mark.asyncio
async def test_budget_only_model_answer_does_not_discard_the_rest_of_a_request(monkeypatch):
    parser = ProfileInterpreter("", "", ollama_url="http://localhost:11434", ollama_model="gemma")

    async def complete(*args):
        return {"budget_rub": 80_000}

    monkeypatch.setattr(parser, "complete", complete)
    with pytest.raises(ClarificationRequired):
        await parser.interpret("до 80 тыс, надо снимать концерты и клипы", default_unlimited=True)


def test_stability_intent_keeps_additional_requirements():
    profile = {"scenario": "gaming", "budget_rub": 80_000,
               "unverified_requests": ["чтоб не троттлил", "прямой видеовыход"]}
    normalize_scenario(profile, "Нужен телефон без троттлинга до 80 000 с видеовыходом")
    assert profile["scenario"] == "no_throttle"
    assert profile["budget_rub"] == 80_000
    assert profile["unverified_requests"] == ["прямой видеовыход"]


def test_gaming_phone_and_phone_for_games_treat_passive_cooling_differently():
    def candidate(name, active_cooling, antutu):
        return Candidate(model_id=name, offer_id=name, sku=name, name=name, storage_gb=256, region="cn",
                         price_rub=0, delivery_rub=0, in_stock=False, price_reference="unverified",
                         specs=PhoneSpecs(active_cooling=active_cooling, antutu_11=antutu))

    active = candidate("OnePlus Ace 7", True, None)
    passive = candidate("Vivo X300 Ultra", False, 4_200_000)
    rows = [passive, active]
    profile = Profile(budget_rub=None, scenario="gaming")
    dedicated = rank_candidates(rows, profile, date.today())
    assert [item.candidate for item in dedicated] == [active]
    assert dedicated[0].request_matches[0].value == "Встроенный вентилятор"
    general = rank_candidates(rows, profile.model_copy(update={"scenario": "gaming_general"}), date.today())
    assert [item.candidate for item in general] == [active, passive]
    assert "Пассивное охлаждение." in general[1].tradeoffs[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", [{"budget_rub": None, "needs_clarification": True},
                                   {"budget_rub": None, "unverified_requests": ["гречка"]}])
async def test_irrelevant_input_requests_clarification(monkeypatch, reply):
    parser = ProfileInterpreter("", "", ollama_url="http://localhost:11434", ollama_model="gemma")

    async def complete(*args):
        return reply

    monkeypatch.setattr(parser, "complete", complete)
    with pytest.raises(ClarificationRequired):
        await parser.interpret("гречка", default_unlimited=True)


@pytest.mark.asyncio
async def test_semantic_retry_preserves_budget_and_recovers_intent(monkeypatch):
    from techscout.adapters.openrouter import ProfileInterpreter

    parser = ProfileInterpreter("", "", ollama_url="http://localhost:11434", ollama_model="gemma")
    responses = iter([
        {"budget_rub": 80000},
        {"budget_rub": None, "scenario": "photo_video", "filters": {"ios": {"mode": "exclude"}}},
    ])

    async def complete(*args):
        return next(responses)

    monkeypatch.setattr(parser, "complete", complete)
    profile = await parser.interpret("до 80 тыс, без айфона, чтобы снимать концерты и клипы", default_unlimited=True)
    assert profile.scenario == "photo_video"
    assert profile.budget_rub == 80000
    assert profile.filters["ios"].mode == "exclude"
