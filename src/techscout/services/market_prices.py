import csv
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal
from statistics import median


def comparable_price(values) -> Decimal | None:
    prices = sorted(Decimal(value) for value in values)
    # Ignore a fourth outlier if a group of three is internally consistent.
    for size in (4, 3):
        windows = [prices[i:i + size] for i in range(len(prices) - size + 1)]
        close = [window for window in windows if window[-1] <= window[0] * Decimal("1.15")]
        if close:
            return median(min(close, key=lambda window: window[-1] / window[0]))
    return None


def apply_ozon_prices(catalog: str, observations: str) -> str:
    """Apply the median of 3–4 comparable prices for the same SKU and observation date."""
    data = defaultdict(dict)
    for row in csv.DictReader(io.StringIO(observations)):
        observed_on = date.fromisoformat(row["observed_on"])
        amount = Decimal(row["price_rub"])
        if not amount.is_finite() or amount <= 0 or not row["listing_id"].isdigit():
            raise ValueError("Invalid Ozon price observation")
        listings = data[row["sku"], observed_on]
        listing_id = row["listing_id"]
        if listing_id in listings:
            raise ValueError(f"Duplicate listing observation: {listing_id}")
        listings[listing_id] = amount

    estimates = {}
    for (sku, observed_on), listings in sorted(data.items()):
        if len(set(listings)) > 4:
            raise ValueError(f"Expected at most four listings for {sku}")
        if (estimate := comparable_price(listings.values())) is not None:
            estimates[sku] = (estimate, observed_on)

    reader = csv.DictReader(io.StringIO(catalog))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=reader.fieldnames, lineterminator="\n")
    writer.writeheader()
    for row in reader:
        if row["sku"] in estimates:
            amount, checked_on = estimates[row["sku"]]
            row.update(price_rub=str(amount), price_checked_on=checked_on.isoformat(),
                       price_reference="ozon", in_stock="true")
        writer.writerow(row)
    return output.getvalue()
