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
