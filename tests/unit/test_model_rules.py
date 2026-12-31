"""Catalog and selection invariants. Construct invalid results independently of the ranking algorithm."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from techscout.domain.models import Candidate, Profile, Selection, SelectionItem


def item(rank=1, model_id="a", **change):
    data = dict(
        model_id=model_id,
        offer_id=f"offer-{rank}",
        name=model_id,
        sku=f"sku-{rank}",
        storage_gb=128,
        region="global",
        price_rub=29000,
        delivery_rub=1000,
    )
    return SelectionItem(rank=rank, score=1, candidate=Candidate(**(data | change)), explanation=["NFC"])


def selection(items, **change):
    data = dict(id="s", profile=Profile(budget_rub=30000, confirmed=True), status="found", items=items)
    return Selection(**(data | change))


@pytest.mark.parametrize(
    "invalid",
    [
        {"priorities": ["camera", "camera"]},
        {"filters": {"nfc": {"mode": "require", "value": 1}}},
        {"filters": {"wired_watts": {"mode": "require"}}},
        {"filters": {"wired_watts": {"mode": "require", "value": 0}}},
        {"filters": {"support_years": {"mode": "require", "value": 11}}},
        {"fact_filters": [{"label": "Память", "fact": "storage_gb", "operator": "min", "value": True}]},
        {"fact_filters": [{"label": "Реклама", "fact": "ad", "operator": "equals", "value": 1}]},
    ],
)
def test_invalid_profile_rules(invalid):
    with pytest.raises(ValidationError):
        Profile(budget_rub=30000, **invalid)


@pytest.mark.parametrize("years", [1, 10])
def test_support_filter_includes_both_endpoints(years):
    profile = Profile(budget_rub=30000, filters={"support_years": {"mode": "require", "value": years}})
    assert profile.filters["support_years"].value == years


@pytest.mark.parametrize(
    "invalid",
    [
        {"price_checked_on": None},
        {"is_demo": True},
        {"in_stock": False},
        {"price_rub": 0},
    ],
)
def test_market_offer_requires_all_four_conditions(invalid):
    valid = dict(price_reference="market_listing", price_checked_on=date(2026, 1, 1), is_demo=False)
    assert item(**valid).candidate.total_rub == 30000
    with pytest.raises(ValidationError, match="рыночной цены"):
        item(**(valid | invalid))


@pytest.mark.parametrize("delivery", ["999.99", "1000.00", "1000.01"])
def test_invariant_checks_delivery_down_to_one_kopeck(delivery):
    valid = item()
    other = item(rank=2, model_id="b", delivery_rub=delivery)
    if delivery == "1000.01":
        with pytest.raises(ValidationError, match="бюджет"):
            selection([valid, other])
    else:
        result = selection([valid, other])
        assert result.items[1].candidate.total_rub == Decimal(delivery) + 29000


def test_selection_rejects_unconfirmed_profile_even_if_all_items_fit():
    with pytest.raises(ValidationError, match="не подтверждён"):
        selection([item()], profile=Profile(budget_rub=30000, confirmed=False))


@pytest.mark.parametrize("empty", [True, False])
def test_selection_status_must_correspond_to_items(empty):
    with pytest.raises(ValidationError, match="Статус"):
        selection([] if empty else [item()], status="found" if empty else "empty", relax_hint="Бюджет")


def test_empty_selection_needs_a_way_forward():
    with pytest.raises(ValidationError, match="пояснения"):
        selection([], status="empty")
    assert selection([], status="empty", relax_hint="Измените бюджет").items == []


def test_distinct_offers_of_one_model_must_not_occupy_two_places():
    with pytest.raises(ValidationError, match="Повтор модели"):
        selection([item(), item(rank=2)])


@pytest.mark.parametrize("rank", [1, 3])
def test_selection_has_no_duplicate_or_missing_ranks(rank):
    with pytest.raises(ValidationError, match="ранги"):
        selection([item(), item(rank=rank, model_id="b")])


def test_explicit_unlimited_budget_does_not_eliminate_valid_offer():
    profile = Profile(budget_rub=None, confirmed=True)
    assert selection([item()], profile=profile).items[0].candidate.total_rub == 30000
