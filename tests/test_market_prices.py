import csv
import io

import pytest

from techscout.services.market_prices import apply_ozon_prices


CATALOG = (
    "sku,price_rub,price_checked_on,price_reference,in_stock\n"
    "cn512,0,,unverified,false\n"
    "global512,0,,unverified,false\n"
)


def test_price_requires_three_close_distinct_listings_for_the_exact_sku():
    observations = (
        "sku,observed_on,listing_id,price_rub\n"
        "cn512,2026-12-01,11,81000\n"
        "cn512,2026-12-01,12,84000\n"
        "cn512,2026-12-01,13,85000\n"
        "cn512,2026-12-01,14,140000\n"
        "global512,2026-12-01,15,90000\n"
        "global512,2026-12-01,16,91000\n"
        "global512,2026-12-01,17,125000\n"
    )
    rows = list(csv.DictReader(io.StringIO(apply_ozon_prices(CATALOG, observations))))
    assert rows[0] == {"sku": "cn512", "price_rub": "84000", "price_checked_on": "2026-12-01",
                       "price_reference": "ozon", "in_stock": "true"}
    assert rows[1]["price_reference"] == "unverified"
    assert rows[1]["price_rub"] == "0"


def test_listing_cannot_count_twice():
    observations = (
        "sku,observed_on,listing_id,price_rub\n"
        "cn512,2026-12-01,11,81000\n"
        "cn512,2026-12-01,11,82000\n"
    )
    with pytest.raises(ValueError, match="Duplicate listing"):
        apply_ozon_prices(CATALOG, observations)
