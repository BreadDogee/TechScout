from datetime import date

from techscout.adapters.ozon import confirmed_edition, listing_id
from techscout.adapters.support_registry import explicit_policy, psti_rows, vivo_rows
from techscout.adapters import stress_tests
from techscout.adapters.web_search import Evidence, matches_model
from techscout.services.catalog_research import regional_policy


def test_ozon_edition_uses_seller_answer_and_rejects_mixed_market():
    title = "OnePlus 15 16/512 ГБ, Nano-SIM, eSIM"
    assert confirmed_edition(title, "OnePlus 15") is None
    assert confirmed_edition(title, "OnePlus 15", ("Это международная версия CPH2747.",)) == "global"
    assert confirmed_edition(title, "OnePlus 15", ("Китайская версия PLK110.",)) == "cn"
    assert confirmed_edition(title, "OnePlus 15", ("В продаже CPH2749 для рынка США.",)) == "other"
    assert confirmed_edition(title, "OnePlus 15", ("Глобальная версия CPH2747.", "В продаже PLK110.")) is None
    assert confirmed_edition(title, "OnePlus 15", ("Сейчас версия США. Партии товара меняются.",)) == "ambiguous"
    assert listing_id("https://www.ozon.ru/product/oneplus-15-3103154024/questions/") == "3103154024"


def test_public_registries_use_exact_model_and_separate_os_from_patches():
    assert psti_rows(["OnePlus 15R 31-Dec-2031", "OnePlus 15", "13-Nov-2031"], "oneplus") == {
        "oneplus 15r": date(2031, 12, 31), "oneplus 15": date(2031, 11, 13),
    }
    assert psti_rows([], "oppo", '<script>const items=[{"status":"1","name":"OPPO Find X9 Pro",'
                     '"date":"2031/10/28"}]</script>') == {"oppo find x9 pro": date(2031, 10, 28)}
    assert vivo_rows(["X500 Pro End date: 11/2031 at least(Global) Frequency: Every 30 days "
                      "Shipped version: Android 17 Future version: Andorid 18&19&20&21&22 at least (Global)"]) == {
        "vivo x500 pro": (date(2031, 11, 1), 5),
    }
    assert explicit_policy("5-Year Smooth Experience | 4 Generations of Android Version Upgrades + "
                           "6 Years of Security Updates") == {"os_update_generations": 4, "security_update_years": 6}
    official = Evidence("https://www.iqoo.com/in/products/iqoo15r", "iQOO 15R",
                        "4 Generations of Android Version Upgrades + 6 Years of Security Updates", "official", True)
    assert regional_policy([official], "cn") == {}
    assert regional_policy([official], "global")["security_update_years"] == 6


def test_stress_table_keeps_model_and_benchmark_together():
    url = "https://www.notebookcheck.net/iQOO-15-review.1201656.0.html"
    source = Evidence(url, "Vivo iQOO 15 review", "Wild Life Stress Test Stability\n"
                      "Other Phone\n70.9 %\nVivo iQOO 15 Adreno 840\n65.9 %\nWild Life Extreme Stress Test\n"
                      "Vivo iQOO 15 Adreno 840\n65.8 %\nOnly available on our China version.", "review", True)
    assert stress_tests.tested_edition(source.text) == "cn"
    assert stress_tests.stress_measurements(source, "Vivo iQOO 15", matches_model)["sustained_performance_pct"] == 65.9
