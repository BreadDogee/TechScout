import pytest
from datetime import date, timedelta

from techscout.adapters.memory import MemoryRepository
from techscout.adapters.retailer import retailer_offer
from techscout.adapters.web_search import Evidence, ForumReferences, PageText, direct_result
from techscout.adapters.xiaomi_support import XiaomiSupportRegistry, support_dates
from techscout.domain.models import Candidate, Profile, RequestMatch
from techscout.services.catalog_research import listing_prices, parserdata_prices, verified_charging, verified_features, verified_pwm
from techscout.services.live_check import LiveCheck, model_detail_question, model_only, named_models, source_quote, trusted_citation
from techscout.services.selection import SelectionService


def phone(name="Vivo iQOO Neo12", offer_id="neo"):
    return Candidate(model_id=offer_id, offer_id=offer_id, sku=offer_id, region="cn", name=name,
                     ram_gb=12, storage_gb=256, price_rub=0, delivery_rub=0, in_stock=False,
                     price_reference="unverified")


def test_model_name_with_spacing_and_exclusion():
    rows = [phone(), phone("Apple iPhone 18 Pro", "pro"), phone("Apple iPhone 18 Pro Max", "max")]
    assert named_models("сколько стоит iQOO Neo 12?", rows) == ("Vivo iQOO Neo12",)
    assert named_models("iPhone 18 Pro Max цена", rows) == ("Apple iPhone 18 Pro Max",)
    assert not named_models("игровой смартфон без iPhone 18 Pro Max", rows)
    assert direct_result("https://www.bing.com/ck/a?u=a1aHR0cHM6Ly93d3cub3pvbi5ydS8") == "https://www.ozon.ru/"


def test_model_detail_question_is_distinct_from_a_filtered_search():
    assert model_detail_question("Какие диапазоны FDD-LTE у Vivo iQOO Neo12?")
    assert not model_detail_question("Какие модели до 80к лучше Vivo iQOO Neo12?")


def test_forum_supplies_primary_links_only():
    parser = ForumReferences()
    parser.feed('<a href="https://4pda.to/forum/index.php?showtopic=123">Комментарий</a>'
                '<a href="https://www.notebookcheck.net/Test.123.0.html#performance">Тест</a>'
                '<a href="https://www.ozon.ru/product/123/">Реклама</a>')
    assert tuple(parser.urls) == ("https://www.notebookcheck.net/Test.123.0.html",)


def test_catalog_charging_reads_explicit_rows_for_matching_edition():
    review = Evidence("https://nanoreview.net/ru/phone/vivo-x300-ultra",
                      "Vivo X300 Ultra", "Китайская версия\nБеспроводная зарядка Да (40 Вт)\nРеверсивная зарядка Да",
                      "review", True)
    faq = Evidence("https://www.mi.com/global/support/faq/details/KA-528019/",
                   "POCO X7 Pro", "Does the POCO X7 Pro support wireless charging? It doesn't support wireless charging.",
                   "official", True)
    assert verified_charging([review], "cn") == {
        "wireless_charging": True, "wireless_watts": 40, "reverse_charging": True,
    }
    assert verified_charging([review], "global") == {}
    assert verified_charging([faq], "global") == {"wireless_charging": False, "wireless_watts": 0}


@pytest.mark.asyncio
async def test_parserdata_confirms_only_matching_in_stock_retail_price():
    url = "https://www.wildberries.ru/catalog/1972071552/detail.aspx"
    title = "Смартфон Find X10 E, 12 256ГБ, china"

    class Provider:
        async def prices(self, products, select_links):
            assert products == [{"name": "OPPO Find X10 E 12/256 ГБ"}]
            assert select_links([{"cards": [{"link": url, "title": title, "price": 56910}]}]) == [url]
            return [
                {"link": url, "status": "OK", "data": {"title": title, "not_found": False, "out_of_stock": False},
                 "offers": [{"price": 56910, "card_price": 52000}]},
                {"link": url, "status": "OK", "data": {"title": title, "not_found": False, "out_of_stock": True},
                 "offers": [{"price": 50000}]},
            ]

    row = phone("OPPO Find X10 E")
    evidence = await parserdata_prices(Provider(), row.name, [row], ())
    assert listing_prices(evidence, row) == {url: 56910}
    assert not listing_prices(evidence, row.model_copy(update={"name": "OPPO Find X10"}))
    assert not listing_prices(evidence, row.model_copy(update={"region": "global"}))


@pytest.mark.asyncio
async def test_market_uses_regular_price_and_rechecks_exact_card():
    url = "https://market.yandex.ru/card/vivo-iqoo-neo-12-cn-12256/123"
    html = (
        '<script type="application/ld+json">{"@type":"Product","sku":"789","name":"iQOO Neo 12 12/256 ГБ",'
        '"offers":{"@type":"Offer","availability":"https://schema.org/InStock","priceCurrency":"RUB",'
        f'"price":45000,"url":"{url}"'
        '}}</script><script>{"name":"Версия","value":"Китай"},'
        '{"value":{"content":[{"type":"price","value":"45000.000000","unit":"₽"}],"feature":"GREEN_PRICE"}},'
        '{"value":{"content":[{"type":"price","value":"48000.000000","unit":"₽"}],"feature":"GRAY_PRICE"}}</script>'
    )
    assert retailer_offer(url, html) == ("iQOO Neo 12 12/256 ГБ CN", 48000)
    assert retailer_offer(url, html.replace("InStock", "OutOfStock")) is None
    assert retailer_offer(url, html.replace("GRAY_PRICE", "DISCOUNT")) is None
    assert retailer_offer(url.replace("/123", "/456"), html) is None

    repository = MemoryRepository([phone()])
    check = LiveCheck(None, "", "", repository=repository)
    today = date(2026, 12, 1)
    row = (await repository.candidates())[0]
    assert await repository.claim_price_check(row, today, today - timedelta(days=7))
    result = await check.save_price(row, [
        Evidence(url, "iQOO Neo 12 12/256 ГБ CN", "", "market", True, regular_price=48000),
    ], today)
    assert result.price_reference == "market_listing"
    assert result.price_rub == 48000
    assert await repository.price_checks() == {"neo": ((url,), today)}


@pytest.mark.parametrize("query", ["s26 ultra", "Galaxy S26Ultra", "самсунг с26 ультра"])
def test_search_accepts_short_samsung_model_names(query):
    rows = [phone("Samsung Galaxy S26 Ultra", "ultra"), phone("Samsung Galaxy S26", "s26")]
    names = named_models(query, rows)
    assert names == ("Samsung Galaxy S26 Ultra",)
    assert model_only(query, names)


@pytest.mark.asyncio
async def test_live_quotes_ignore_user_review_pages():
    parser = PageText()
    parser.feed('<p>200 MP camera</p><div id="comments"><div>first</div><p>user opinion</p></div><p>6000 mAh</p>')
    assert parser.lines == ["200 MP camera", "6000 mAh"]
    review = Evidence("https://nanoreview.net/ru/phone/vivo-iqoo-neo12", "Vivo iQOO Neo12",
                      "user opinion about battery", "review", True)
    checker = LiveCheck(None, "http://unused", "gemma")
    assert await checker.quotes([review], "Vivo iQOO Neo12", ("Аккумулятор",)) == []


def test_live_facts_keep_exact_source_wording_and_require_relevance():
    assert source_quote("Глубина ШИМ", "широтно-импульсная модуляция (ШИМ) 10%.") == (
        "Широтно-импульсная модуляция (ШИМ) 10%."
    )
    assert source_quote("Глубина ШИМ", "4G FDD-LTE：B1/B3/B7/B20") == ""
    assert source_quote("Батарея", "battery capacity is 6,000 mAh") == "Battery capacity is 6,000 mAh"
    assert source_quote("Фронтальная камера", "main camera offers autofocus") == ""
    editorial = Evidence("https://www.notebookcheck-cn.com/Vivo-X300-Pro.1185985.0.html",
                         "Vivo X300 Pro 评测", "Wi-Fi 测试", "review", True)
    assert trusted_citation(editorial, "Vivo X300 Pro")


def test_catalog_repairs_require_exact_feature_rows_and_regional_lab_measurements():
    specs = Evidence("https://nanoreview.net/ru/phone/model", "Model — китайская версия",
                     "ИК-порт Да\neSIM Нет\nСканер отпечатков пальцев Да", "review", True)
    review = Evidence("https://www.notebookcheck.net/Xiaomi-test.1379116.0.html", "Xiaomi 17 Max review",
                      "Our Chinese version was tested. PWM was measured at 119.7 Hz with a maximum modulation depth of 10%.",
                      "review", True)
    assert verified_features([specs], "cn") == {"infrared": True, "esim": False, "fingerprint": True}
    assert verified_features([specs], "global") == {}
    assert verified_pwm(review, "cn")["pwm_modulation_pct"] == 10
    assert verified_pwm(review, "global") == {}


@pytest.mark.asyncio
async def test_live_check_saves_observed_price_but_keeps_cited_gaps_in_snapshot():
    class Search:
        async def search(self, name, urls, *, focus, offers_only, market_variants, include_market):
            assert name == "Vivo iQOO Neo12"
            assert "Мерцание" in focus and not offers_only
            assert include_market == bool(market_variants)
            return [
                Evidence("https://www.vivo.com.cn/vivo/param/iqooneo12", "iQOO Neo12", "Частота 120 Гц.", "official", True),
                Evidence("https://www.ozon.ru/product/neo-12-cn-256-6193680643/",
                         "iQOO Neo 12 CN 12/256 ГБ", "48 610 ₽ 100 000 ₽\nС другими банками", "market", True),
                Evidence("https://www.ozon.ru/product/neo-12-cn-512-6193680650/",
                         "iQOO Neo 12 CN 16/512 ГБ", "39 000 ₽\nС другими банками", "market", True),
            ]

    class Check(LiveCheck):
        async def quotes(self, sources, name, questions):
            return [RequestMatch(label="Мерцание", value="В тесте измерена частота 120 Гц.",
                                 source_url="https://www.vivo.com.cn/vivo/param/iqooneo12")]

    repository = MemoryRepository([phone()])
    today = date(2026, 12, 1)
    service = SelectionService(repository, lambda: today, Check(Search(), "", "", repository=repository))
    profile = Profile(budget_rub=None, confirmed=True, live_check=True,
                      requested_models=("Vivo iQOO Neo12",), unverified_requests=("Мерцание", "Вторая деталь"))
    snapshot, _ = await service.create(profile)
    item = snapshot.items[0]
    assert item.candidate.price_reference == "ozon_listing"
    assert item.candidate.price_rub == 48610
    assert item.request_matches[0].source_url.startswith("https://www.vivo.com.cn")
    assert "Вторая деталь" in item.tradeoffs[0]
    stored = (await repository.candidates())[0]
    assert (stored.price_reference, stored.price_rub, stored.price_checked_on) == ("ozon_listing", 48610, today)
    assert await repository.price_checks() == {"neo": (("6193680643",), today)}


@pytest.mark.asyncio
async def test_weekly_price_refresh_reuses_saved_listing_and_keeps_last_reading_on_failure():
    class Search:
        refreshed = []
        found = True

        async def read_market_listings(self, name, ids):
            self.refreshed.append((name, ids))
            return [Evidence("https://www.ozon.ru/product/6193680643/",
                             "iQOO Neo 12 CN 12/256 ГБ", "49 110 ₽\nС другими банками", "market", True)
                    ] if self.found else []

    start = date(2026, 12, 1)
    stored = phone().model_copy(update={"price_reference": "ozon_listing", "price_rub": 48610,
                                       "price_checked_on": start, "in_stock": True})
    repository = MemoryRepository([stored])
    await repository.remember_price_sources({"neo": ("6193680643",)})
    web = Search()
    checker = LiveCheck(web, "", "", repository=repository)
    profile = Profile(budget_rub=None, confirmed=True, live_check=True, requested_models=(stored.name,))
    assert (await checker.check([stored], profile, start))[0][0].price_rub == 48610
    await checker.refresh_known_prices(start + timedelta(days=6))
    assert not web.refreshed
    await checker.refresh_known_prices(start + timedelta(days=7))
    await checker.refresh_known_prices(start + timedelta(days=7))
    assert web.refreshed == [(stored.name, ("6193680643",))]
    assert (await repository.candidates())[0].price_rub == 49110
    web.found = False
    await checker.refresh_known_prices(start + timedelta(days=14))
    result = (await repository.candidates())[0]
    assert (result.price_rub, result.price_checked_on) == (49110, start + timedelta(days=7))
    await checker.refresh_known_prices(start + timedelta(days=15))
    assert len(web.refreshed) == 2


@pytest.mark.asyncio
async def test_background_price_discovery_checks_exact_configuration_and_remembers_source():
    class Search:
        queries = []

        async def search(self, name, urls, *, focus, offers_only, market_variants, include_market):
            self.queries.append((name, market_variants))
            assert offers_only and include_market
            return [Evidence("https://www.ozon.ru/product/6193680643/",
                             "iQOO Neo 12 CN 12/256 ГБ", "49 110 ₽\nС другими банками", "market", True)]

    start = date(2026, 12, 1)
    exact = phone()
    different = exact.model_copy(update={"offer_id": "different", "storage_gb": 512})
    repository = MemoryRepository([exact, different])
    web = Search()
    checker = LiveCheck(web, "", "", repository=repository)
    await checker.discover_missing_prices(start)
    await checker.discover_missing_prices(start + timedelta(days=1))
    assert web.queries == [(exact.name, ("CN 12/256 ГБ",)), (exact.name, ("CN 12/512 ГБ",))]
    assert await repository.price_checks() == {"neo": (("6193680643",), start), "different": ((), start)}
    stored = {row.offer_id: row for row in await repository.candidates()}
    assert stored["neo"].price_rub == 49110
    assert stored["different"].price_reference == "unverified"


@pytest.mark.asyncio
async def test_live_stress_measurement_changes_ranking_and_cites_exact_test():
    class Search:
        async def search(self, name, urls, *, focus, offers_only, market_variants, include_market):
            assert "CPU Throttling Test" in focus
            if name == "Vivo iQOO Neo12":
                return [Evidence("https://www.chinamobilemag.de/test/neo12.html", name + " China version",
                                 "CPU Throttle Test: gegen Ende des 15-minütigen Testlaufs bricht sie auf 71% ein.",
                                 "review", True)]
            return []

    measured = phone().model_copy(update={"specs": phone().specs.model_copy(update={"speed": 3})})
    unmeasured = phone("Phone Two", "two").model_copy(update={
        "specs": phone().specs.model_copy(update={"antutu_11": 5_000_000, "active_cooling": True}),
    })
    repository = MemoryRepository([measured, unmeasured])
    profile = Profile(budget_rub=None, confirmed=True, live_check=True, scenario="sustained")
    snapshot, _ = await SelectionService(repository, web_check=LiveCheck(Search(), "", "")).create(profile)
    winner, other = snapshot.items
    assert winner.candidate.name == measured.name
    assert winner.candidate.specs.cpu_throttle_pct == 71
    assert winner.request_matches[-1].source_url == "https://www.chinamobilemag.de/test/neo12.html"
    assert all(match.label != "Поиск замеров" for match in other.request_matches)


@pytest.mark.asyncio
async def test_strict_throttling_does_not_show_unmeasured_or_throttled_phones_as_matches():
    model = phone("Samsung Galaxy S26 Ultra").model_copy(update={
        "specs": phone().specs.model_copy(update={"antutu_11": 4_000_000, "sustained_performance_pct": 51.4}),
    })
    svc = SelectionService(MemoryRepository([model]))
    profile = Profile(budget_rub=None, confirmed=True, scenario="no_throttle")
    result, _ = await svc.create(profile)
    assert result.status == "empty"
    assert "15-минутном тесте" in result.relax_hint
    assert not await svc.alternatives(result)


@pytest.mark.asyncio
async def test_unverified_only_does_not_return_unrelated_phones():
    class Check:
        async def check(self, rows, profile, today):
            return rows, {}

    service = SelectionService(MemoryRepository([phone()]), web_check=Check())
    profile = Profile(budget_rub=None, confirmed=True, live_check=True, unverified_requests=("Деталь вне каталога",))
    selection, _ = await service.create(profile)
    assert selection.status == "empty"
    assert await service.alternatives(selection) == []


def test_price_checks_include_fourth_and_fifth_visible_scenario_results():
    rows = [phone(f"Phone {index}", str(index)).model_copy(update={
        "specs": phone().specs.model_copy(update={"antutu_11": 3_000_000}),
    }) for index in range(5)]
    checker = LiveCheck(None, "", "")
    profile = Profile(budget_rub=None, scenario="balance", live_check=True)
    assert set(checker.lookup_groups(rows, profile, date(2026, 12, 2))) == {row.name for row in rows}


@pytest.mark.asyncio
async def test_official_registry_matches_exact_global_model(monkeypatch):
    registry = XiaomiSupportRegistry()
    dates = support_dates([{"productName": "POCO F8 Pro", "status": 1,
                            "launchTime": "2025-11-26T13:21:23Z", "eolTime": "2031-11-26T13:21:44Z"}])

    async def get_dates():
        return dates

    monkeypatch.setattr(registry, "get_dates", get_dates)
    global_edition = phone("POCO F8 Pro", "gl").model_copy(update={"region": "global"})
    chinese_edition = phone("POCO F8 Pro", "cn")
    other_model = phone("POCO F8 Pro Max", "other").model_copy(update={"region": "global"})
    rows = await registry.apply([global_edition, chinese_edition, other_model])
    assert rows[0].updates_until == date(2031, 11, 26)
    assert rows[0].specs.security_update_years == 6
    assert rows[1:] == [chinese_edition, other_model]
