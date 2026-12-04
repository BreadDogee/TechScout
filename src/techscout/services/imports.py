import csv
import io
from techscout.domain.models import Candidate, ImportRow
from techscout.domain.filters import PhoneSpecs

# A simple combined CSV format for the prototype. The separate catalog/offers
# layouts from the accepted ER need confirmation with the team before integration.
REQUIRED = {"model_id", "offer_id", "name", "sku", "storage_gb", "region", "price_rub", "delivery_rub"}
MAX_BYTES = 2 * 1024 * 1024


def validate_file(content: bytes) -> str:
    if len(content) > MAX_BYTES:
        raise OverflowError("Файл больше 2 МБ")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("Требуется CSV в UTF-8") from exc
    columns = csv.DictReader(io.StringIO(text)).fieldnames or []
    if not REQUIRED.issubset(columns):
        raise ValueError("Отсутствуют колонки: " + ", ".join(sorted(REQUIRED - set(columns))))
    return text


def parse_rows(content: str) -> tuple[list[Candidate], list[ImportRow]]:
    candidates, report, seen = [], [], set()
    for number, row in enumerate(csv.DictReader(io.StringIO(content)), 2):
        try:
            if None in row or not all((row.get(k) or "").strip() for k in REQUIRED):
                raise ValueError("Пустое обязательное поле или лишняя колонка")
            values = {k: v for k, v in row.items() if v not in (None, "")}
            if values["region"].strip().lower() == "kr":
                report.append(ImportRow(row_number=number, status="rejected", reason="Корейские версии исключены из каталога"))
                continue
            if values["offer_id"] in seen:
                raise ValueError("Дублирующийся offer_id")
            if values.get("price_reference") in {"ozon", "ozon_listing", "market_listing"}:
                values["is_demo"] = False
            else:
                values["is_demo"] = True
                if values.get("price_reference") == "unverified":
                    values.update(price_rub=0, delivery_rub=0, in_stock=False)
            if values.get("source_url", "").startswith(("javascript:", "data:")):
                raise ValueError("Недопустимый источник")
            values["specs"] = {name: values.pop(name) for name in PhoneSpecs.model_fields if name in values}
            candidate = Candidate.model_validate(values)
            candidates.append(candidate)
            seen.add(candidate.offer_id)
            report.append(ImportRow(row_number=number, status="accepted"))
        except (ValueError, TypeError) as exc:
            # Keep diagnostics bounded and do not echo private row content.
            report.append(ImportRow(row_number=number, status="rejected", reason=type(exc).__name__ + ": неверные поля или идентификатор"))
    return candidates, report
