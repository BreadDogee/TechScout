from datetime import date

from techscout.adapters.web_search import Evidence, PageText, matches_model, source_kind
from techscout.domain.models import Candidate
from techscout.services.catalog_research import Extraction, Variant, catalog_rows, choose_variants


def test_memory_selector_ignores_other_dropdowns():
    parser = PageText()
    parser.feed('<select><option>8 / 512 GB</option></select>'
                '<select name="first_r"><option>12 / 256 ГБ</option><option>16 / 1024 ГБ</option></select>')
    assert parser.configurations == [(12, 256), (16, 1024)]
    assert not matches_model("OnePlus Ace 7", "OnePlus Ace 7 Pro — Specs")
    assert source_kind("https://nanoreview.net.invalid/en/phone/oneplus-ace-7") is None


def test_apple_origin_and_review_memory_merge_without_an_unknown_duplicate():
    sources = [
        Evidence("https://www.apple.com/iphone-duo/specs/", "iPhone Duo", "256 GB, 2 TB", "official", True),
        Evidence("https://www.apple.com/es/iphone-duo/specs/", "iPhone Duo", "256 GB, 2 TB", "official", True),
        Evidence("https://nanoreview.net/ru/phone/apple-iphone-duo", "iPhone Duo", "", "review", True,
                 ((12, 256), (12, 2048))),
    ]
    extraction = Extraction(variants=[Variant(region="unknown", storage_gb=capacity, source=0)
                                      for capacity in (256, 2048)], facts=[])
    existing = Candidate(model_id="seed-id", offer_id="seed-offer", sku="seed-sku", name="Apple iPhone Duo",
                         region="unknown", storage_gb=256, ram_gb=12, price_rub=90000, delivery_rub=0)
    rows = catalog_rows(existing.name, [existing], choose_variants(extraction, sources), extraction, sources,
                        date(2026, 12, 1))
    assert [(row.region, row.storage_gb, row.ram_gb) for row in rows] == [
        ("global", 256, 12), ("global", 2048, 12),
    ]
    assert rows[0].offer_id == existing.offer_id
    assert rows[0].price_rub == existing.price_rub
    assert rows[1].model_id == existing.model_id


def test_review_does_not_assign_unverified_capacity_to_existing_region():
    sources = [Evidence("https://nanoreview.net/en/phone/oneplus-16", "OnePlus 16", "", "review", True,
                        ((12, 256), (16, 512)))]
    existing = Candidate(model_id="seed-id", offer_id="seed-offer", sku="seed-sku", name="OnePlus 16",
                         region="cn", storage_gb=256, ram_gb=12, price_rub=0, delivery_rub=0)
    extraction = Extraction(variants=[], facts=[])
    rows = catalog_rows(existing.name, [existing], choose_variants(extraction, sources), extraction, sources,
                        date(2026, 12, 1))
    assert [(row.region, row.storage_gb) for row in rows] == [("cn", 256)]
