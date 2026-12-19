from datetime import date
from .filters import Criterion, FactConstraint, FilterChoice, FEATURE_LABELS, SCORE_LABELS, SCREEN_BANDS, SEGMENTS, support_target
from .models import PHOTO_VIDEO_RESULT_LIMIT, Alternative, Candidate, EditionResult, Profile, RequestMatch, SelectionItem
from .scenario_ranking import scenario_details, scenario_quality as preset_quality


PHONE_TIERS = {"ultra_flagship": 0, "flagship": 1, "sub_flagship": 2, "budget": 3}


def performance_evidence(c: Candidate) -> tuple[bool, float, int]:
    specs = c.specs
    gpu = specs.sustained_performance_pct if specs.stress_test_source_url else None
    cpu = specs.cpu_throttle_pct if specs.cpu_test_source_url else None
    severe_drop = (gpu is not None and gpu < 60) or (cpu is not None and cpu < 70)
    stability = min((value for value in (gpu, cpu) if value is not None), default=0)
    peak = max((specs.antutu_11 or 0) // 43_000, (specs.geekbench_6_multi or 0) // 100)
    return severe_drop, stability, peak


def check_filter(c: Candidate, criterion: Criterion, choice: FilterChoice, today: date) -> tuple[bool | None, str]:
    if criterion == Criterion.ENDURANCE and c.specs.endurance_minutes is not None:
        return c.specs.endurance_minutes >= 32 * 60, "Долгая автономная работа"
    if criterion == Criterion.SPEED:
        severe_drop, _, peak = performance_evidence(c)
        speed = c.specs.speed
        if speed is None and c.source_url and c.checked_on:
            speed = c.performance
        high = True if peak >= 80 else speed >= 4 if speed is not None else None
        return (False if severe_drop else high), "Высокая производительность"
    if criterion in SCORE_LABELS:
        score = getattr(c.specs, criterion.value)
        if score is None and c.source_url and c.checked_on:
            score = {Criterion.ENDURANCE: c.battery, Criterion.SPEED: c.performance}.get(criterion)
        label = f"{SCORE_LABELS[criterion]} ≥ 4/5"
        if criterion == Criterion.TELEPHOTO and c.specs.os == "ios":
            return False, label
        if criterion in {Criterion.RAM, Criterion.OS_SPEED}:
            shell = c.specs.os_skin.casefold() if c.specs.os_skin else None
            preferred = ("originos",) if criterion == Criterion.RAM else ("originos", "coloros")
            return (None if shell is None else shell.startswith(preferred)), SCORE_LABELS[criterion]
        return (None if score is None else score >= 4), label
    if criterion in SCREEN_BANDS:
        lower, upper, label = SCREEN_BANDS[criterion]
        size = c.specs.screen_inches
        return (None if size is None else lower <= size < upper), label
    if criterion in SEGMENTS:
        segment = c.specs.segment
        return (None if segment is None else segment == criterion.value), SEGMENTS[criterion]
    if criterion == Criterion.PWM:
        depth = c.specs.pwm_modulation_pct
        return (None if depth is None else depth <= 10), "Глубина модуляции ШИМ ≤ 10%"
    if criterion == Criterion.SUPPORT:
        years = choice.value or 1
        return (None if c.updates_until is None else c.updates_until >= support_target(today, years)), f"Обновления ещё ≥ {years} лет"
    if criterion in {Criterion.WIRED, Criterion.WIRELESS_WATTS}:
        watts = getattr(c.specs, criterion.value)
        if criterion == Criterion.WIRELESS_WATTS:
            supported = c.specs.has_wireless_charging
            watts = 0 if supported is False else watts if supported is True else None
        label = "Проводная зарядка" if criterion == Criterion.WIRED else "Беспроводная зарядка"
        return (None if watts is None else watts >= (choice.value or 1)), f"{label} ≥ {choice.value} Вт"
    if criterion == Criterion.NFC:
        present = c.nfc_payment
    elif criterion == Criterion.GLOBAL:
        region = c.region.strip().lower()
        present = None if region in {"", "unknown", "неизвестно"} else region == "global"
    elif criterion == Criterion.IOS:
        present = None if c.specs.os is None else c.specs.os == "ios"
    elif criterion == Criterion.WIRELESS:
        present = c.specs.has_wireless_charging
    else:
        present = getattr(c.specs, criterion.value)
    return present, FEATURE_LABELS[criterion]


def matching_filter_reasons(c: Candidate, p: Profile, today: date) -> list[str] | None:
    alternatives: dict[str, list[str]] = {}
    reasons = []
    for criterion, choice in p.filters.items():
        present, label = check_filter(c, criterion, choice, today)
        group = "screen" if criterion in SCREEN_BANDS else "segment" if criterion in SEGMENTS else None
        if choice.mode == "require" and group:
            matches = alternatives.setdefault(group, [])
            if present is True:
                matches.append(label)
            continue
        if present is not (choice.mode == "require"):
            return None
        reasons.append(f"По условию «{label}»: {'да' if present else 'нет'}.")
    if any(not matches for matches in alternatives.values()):
        return None
    for matches in alternatives.values():
        reasons.extend(f"По условию «{label}»: да." for label in matches)
    return reasons


def fact_value(candidate: Candidate, name: str):
    if name == "wireless_charging":
        return candidate.specs.has_wireless_charging
    if name == "wireless_watts":
        supported = candidate.specs.has_wireless_charging
        return 0 if supported is False else candidate.specs.wireless_watts if supported is True else None
    return getattr(candidate, name, getattr(candidate.specs, name, None))


def fact_matches(candidate: Candidate, constraint: FactConstraint) -> bool | None:
    actual = fact_value(candidate, constraint.fact)
    expected = constraint.value
    if actual is None:
        return None
    if constraint.operator in {"min", "max"}:
        if type(actual) not in {int, float}:
            return None
        return actual >= expected if constraint.operator == "min" else actual <= expected
    if isinstance(actual, str) and isinstance(expected, str):
        actual = actual.casefold().replace("ё", "е")
        expected = expected.casefold().replace("ё", "е")
    elif type(actual) is not type(expected) and not (type(actual) in {int, float} and type(expected) in {int, float}):
        return None
    if constraint.operator == "contains":
        return isinstance(actual, str) and isinstance(expected, str) and expected in actual
    return actual == expected if constraint.operator == "equals" else actual != expected


def fact_display(name: str, value) -> str:
    if name == "battery_type":
        return {"silicon_carbon": "Кремний-углеродный (Si/C)", "lithium_ion": "Литий-ионный"}.get(value, str(value))
    if name == "endurance_minutes":
        hours, minutes = divmod(value, 60)
        return f"{hours} ч {minutes:02} мин в тесте NanoReview"
    if name == "camera_rating":
        return "Подходит для фотосъёмки"
    if isinstance(value, bool):
        return "Есть" if value else "Нет"
    unit = {"battery_mah": " мА·ч", "peak_hdr_nits": " нит (HDR)", "wired_watts": " Вт",
            "wireless_watts": " Вт", "ram_gb": " ГБ", "storage_gb": " ГБ"}.get(name, "")
    return f"{value}{unit}"


def request_details(candidate: Candidate, profile: Profile, today: date) -> list[RequestMatch]:
    def description(fact: FactConstraint):
        value = fact_display(fact.fact, fact_value(candidate, fact.fact))
        if fact.fact == "camera_rating" and candidate.specs.camera_rating_estimated:
            return candidate.specs.photo_note or "Возможности камеры оценены предварительно"
        return value

    matches = [
        RequestMatch(label=fact.label, value=description(fact))
        for fact in profile.fact_filters if fact_matches(candidate, fact) is True
    ]
    for criterion, choice in profile.filters.items():
        present, label = check_filter(candidate, criterion, choice, today)
        if present is not (choice.mode == "require"):
            continue
        specs = candidate.specs
        source_url = None
        if criterion == Criterion.TELEPHOTO and present and specs.telephoto_details:
            label, value, source_url = "Сильный телеобъектив", specs.telephoto_details, specs.telephoto_source_url
        elif criterion == Criterion.FRONT_CAMERA and present and specs.front_camera_details:
            label, value, source_url = "Хорошая фронтальная камера", specs.front_camera_details, specs.front_camera_source_url
        elif criterion == Criterion.PWM:
            label = "Глубина модуляции ШИМ"
            value = specs.pwm_note or f"{specs.pwm_modulation_pct:g}%".replace(".", ",")
            source_url = specs.pwm_source_url
        elif criterion == Criterion.SPEED and present:
            measurements, _ = scenario_details(candidate, "sustained")
            matches.extend(measurements)
            if not measurements:
                matches.append(RequestMatch(label=label, value="Высокая пиковая производительность по каталогу"))
            continue
        elif criterion == Criterion.SPEED and performance_evidence(candidate)[0]:
            measurements, _ = scenario_details(candidate, "sustained")
            matches.extend(measurements)
            continue
        elif criterion == Criterion.ULTRAWIDE and choice.mode == "require" and candidate.specs.ultrawide_details:
            label, value = "Сильная сверхширокоугольная камера", candidate.specs.ultrawide_details
        elif criterion == Criterion.ENDURANCE and present and candidate.specs.endurance_minutes:
            label, value = "Автономность", fact_display("endurance_minutes", candidate.specs.endurance_minutes)
        elif criterion == Criterion.MAIN_CAMERA and present:
            label, value = "Основная камера", candidate.specs.photo_note or "Подходит по основному объективу"
        elif criterion == Criterion.IOS:
            label = "Операционная система"
            value = candidate.specs.os_skin or ("iOS" if present else "Android" if candidate.specs.os == "android" else "Другая ОС")
        elif criterion == Criterion.WIRELESS:
            watts = candidate.specs.wireless_watts
            value = f"{watts} Вт" if present and watts else "Есть" if present else "Нет"
        elif criterion == Criterion.REVERSE:
            value = "Есть" if present else "Нет"
        else:
            label = label.split(" ≥ ")[0]
            value = "Соответствует" if present else "Исключено"
        matches.append(RequestMatch(label=label, value=value, source_url=source_url))
    return matches


def eligible(c: Candidate, p: Profile, today: date) -> bool:
    if c.price_reference == "unverified":
        price_matches = p.budget_rub is None
    else:
        price_matches = c.in_stock and (p.budget_rub is None or c.total_rub <= p.budget_rub)
    return (c.is_active and c.region != "kr" and price_matches
            and (not p.nfc_required or c.nfc_payment is True)
            and c.storage_gb >= p.min_storage_gb
            and (not p.years or (c.updates_until is not None
                                 and c.updates_until >= support_target(today, p.years)))
            and not p.unverified_requests
            and all(fact_matches(c, fact) is True for fact in p.fact_filters)
            and matching_filter_reasons(c, p, today) is not None)


def requested_priorities(profile: Profile) -> tuple[str, ...]:
    if profile.priorities:
        return profile.priorities
    required = {key for key, choice in profile.filters.items() if choice.mode == "require"}
    facts = {condition.fact for condition in profile.fact_filters if condition.operator in {"equals", "min"}}
    return tuple(
        name for name, requested in (
            ("camera", Criterion.MAIN_CAMERA in required or "camera_rating" in facts),
            ("battery", Criterion.ENDURANCE in required or "endurance_minutes" in facts),
            ("performance", Criterion.SPEED in required),
        ) if requested
    )


def scenario_quality(candidate: Candidate, priorities: tuple[str, ...]) -> tuple[int, int]:
    specs = candidate.specs
    camera = specs.camera_rating
    if camera is not None and specs.camera_rating_estimated:
        camera = max(0, camera - 2)
    evidence = {
        "camera": camera,
        "battery": min(100, round(specs.endurance_minutes / 27)) if specs.endurance_minutes is not None else None,
        "performance": specs.speed * 20 if specs.speed is not None else None,
    }
    if candidate.source_url and candidate.checked_on:
        for priority in priorities:
            previous = getattr(candidate, priority)
            if evidence[priority] is None and previous is not None:
                evidence[priority] = previous * 20
    values = [evidence[priority] for priority in priorities if evidence[priority] is not None]
    return len(values), sum(values)


def rank_candidates(candidates: list[Candidate], profile: Profile, today: date, *, limit: int | None = None) -> list[SelectionItem]:
    priorities = requested_priorities(profile)
    front_choice = profile.filters.get(Criterion.FRONT_CAMERA)
    front_required = front_choice is not None and front_choice.mode == "require"
    dedicated_filters = {Criterion.TELEPHOTO, Criterion.FRONT_CAMERA, Criterion.PWM, Criterion.SPEED}
    result_limit = limit or (PHOTO_VIDEO_RESULT_LIMIT if profile.scenario == "photo_video" or front_required
                             else 5 if profile.scenario or dedicated_filters.intersection(profile.filters) else 3)

    budget = profile.budget_rub
    prioritize_tiers = budget is None or budget >= 50_000
    speed_choice = profile.filters.get(Criterion.SPEED)
    speed_required = speed_choice is not None and speed_choice.mode == "require"

    def performance_note(c: Candidate) -> list[str]:
        if speed_required and not performance_evidence(c)[1]:
            return ["Высокая пиковая скорость. Стабильность при длительной нагрузке не подтверждена испытанием."]
        return []

    def rank_key(c: Candidate):
        tier = PHONE_TIERS.get(c.specs.segment, len(PHONE_TIERS)) if prioritize_tiers else 0
        supported, score = scenario_quality(c, priorities)
        minutes = (c.specs.endurance_minutes or 0) if "battery" in priorities else 0
        scenario_rank = tuple(-value for value in preset_quality(c, profile.scenario)) if profile.scenario else ()
        _, stability, peak = performance_evidence(c) if speed_required else (False, 0, 0)
        active_cooling = speed_required and c.specs.active_cooling is True
        front_score = (c.specs.front_camera or 0) if front_required else 0
        return (*scenario_rank, -stability, not active_cooling, -peak, -supported, -score, -minutes,
                -front_score, tier, c.price_reference == "unverified",
                c.total_rub, c.model_id, c.offer_id)

    ordered = sorted((c for c in candidates if eligible(c, profile, today)
                      and (not profile.scenario or preset_quality(c, profile.scenario)[0])), key=rank_key)
    if not profile.scenario and not priorities and not profile.filters and not profile.fact_filters and (budget is None or budget >= 100_000):
        premium = [c for c in ordered if c.specs.segment in {"ultra_flagship", "flagship"}]
        if premium:
            ordered = premium
    result = []
    seen = set()
    camera_systems = set()
    for c in ordered:
        family = c.name.casefold()
        if family in seen:
            continue
        if profile.scenario in {"photo", "photo_video", "video"} and c.specs.photo_note and c.specs.video_note:
            camera_system = (c.specs.photo_note, c.specs.video_note)
            if camera_system in camera_systems:
                continue
            camera_systems.add(camera_system)
        seen.add(family)
        budget_reason = ("Подбор без лимита цены." if budget is None
                         else f"Итоговая стоимость {c.total_rub} ₽ не превышает бюджет.")
        reasons = [budget_reason,
                   f"Память: {c.storage_gb} ГБ; регион: {c.region}.",
                   f"Поддержка до {c.updates_until}" if c.updates_until else "Срок поддержки неизвестен."]
        reasons.extend(matching_filter_reasons(c, profile, today) or [])
        for name in profile.priorities:
            label = {"camera": "Камера", "battery": "Автономность", "performance": "Производительность"}[name]
            value = getattr(c, name) if c.source_url and c.checked_on else None
            reasons.append(f"{label}: оценка сценария {value}/5." if value is not None
                           else f"{label}: проверенной оценки нет.")
        if c.source_url:
            reasons.append("Характеристики сверены по источнику каталога.")
        if c.is_demo:
            reasons.append("Учебное предложение, не реальная цена.")
        facts, tradeoffs = scenario_details(c, profile.scenario)
        editions = {}
        siblings = (row for row in candidates if row.is_active and row.name.casefold() == family
                    and row.region in {"cn", "global"} and row.region != c.region)
        for sibling in sorted(siblings, key=lambda row: (not eligible(row, profile, today),
                              row.storage_gb < profile.min_storage_gb, row.price_reference == "unverified", rank_key(row))):
            if sibling.region in editions:
                continue
            if any(check_filter(sibling, criterion, profile.filters[criterion], today)[0]
                   is not (profile.filters[criterion].mode == "require")
                   for criterion in (
                       Criterion.TELEPHOTO, Criterion.ULTRAWIDE, Criterion.FRONT_CAMERA, Criterion.PWM,
                       Criterion.SPEED, Criterion.THERMALS, Criterion.WIRELESS, Criterion.WIRELESS_WATTS, Criterion.REVERSE,
                   )
                   if criterion in profile.filters):
                continue
            if profile.scenario == "no_throttle" and not preset_quality(sibling, profile.scenario)[0]:
                continue
            matches, caveats = scenario_details(sibling, profile.scenario)
            if not eligible(sibling, profile, today):
                if budget is not None and sibling.price_reference == "unverified":
                    caveats.append("Цена этой версии не подтверждена.")
                elif budget is not None and sibling.total_rub > budget:
                    caveats.append("Эта версия дороже указанного бюджета.")
                else:
                    caveats.append("Эта конфигурация не проходит все условия запроса.")
            editions[sibling.region] = EditionResult(candidate=sibling, tradeoffs=caveats + performance_note(sibling),
                                                     request_matches=matches + request_details(sibling, profile, today))
        result.append(SelectionItem(rank=len(result) + 1, score=scenario_quality(c, priorities)[1], candidate=c, explanation=reasons,
                                    request_matches=facts + request_details(c, profile, today),
                                    tradeoffs=tradeoffs + performance_note(c),
                                    editions=list(editions.values())))
        if len(result) == result_limit:
            break
    return result


def nearest_candidates(candidates: list[Candidate], profile: Profile, today: date) -> list[Alternative]:
    ranked = []
    budget = profile.budget_rub
    for candidate in candidates:
        price_unknown = candidate.price_reference == "unverified"
        if not candidate.is_active or candidate.region == "kr" or not (candidate.in_stock or price_unknown):
            continue
        if profile.scenario in {"flip", "foldable"} and not preset_quality(candidate, profile.scenario)[0]:
            continue
        telephoto = profile.filters.get(Criterion.TELEPHOTO)
        if telephoto and telephoto.mode == "require" and candidate.specs.os == "ios":
            continue
        failures = []
        if profile.scenario == "gaming" and candidate.specs.active_cooling is not True:
            failures.append("Пассивное охлаждение." if candidate.specs.active_cooling is False
                            else "Активное охлаждение не подтверждено.")
        over_budget = max(0, candidate.total_rub - budget) if budget is not None else 0
        if price_unknown and budget is not None:
            failures.append("Сопоставимая цена этой модификации не подтверждена.")
        elif over_budget:
            amount = f"{over_budget:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")
            failures.append(f"Выше бюджета на {amount} ₽.")
        if candidate.storage_gb < profile.min_storage_gb:
            failures.append(f"Память: {candidate.storage_gb} ГБ при минимуме {profile.min_storage_gb} ГБ.")
        for fact in profile.fact_filters:
            actual = fact_matches(candidate, fact)
            if actual is not True:
                if fact.operator == "not_equals":
                    break
                status = "нет данных" if actual is None else fact_display(fact.fact, fact_value(candidate, fact.fact))
                failures.append(f"{fact.label}: {status}.")
        else:
            actual = True
        if actual is not True:
            continue
        failures.extend(f"{label}: в каталоге нет данных для проверки." for label in profile.unverified_requests)

        checks = dict(profile.filters)
        if profile.nfc_required:
            if candidate.nfc_payment is not True:
                failures.append("Оплата по NFC не подтверждена.")
        if profile.years:
            support = FilterChoice(mode="require", value=profile.years)
            if check_filter(candidate, Criterion.SUPPORT, support, today)[0] is not True:
                failures.append(f"Срок обновлений меньше {profile.years} лет или неизвестен.")
        alternatives: dict[str, list[tuple[bool | None, str]]] = {}
        blocked = False
        for criterion, choice in checks.items():
            present, label = check_filter(candidate, criterion, choice, today)
            if choice.mode == "exclude":
                if present is not False:
                    blocked = True
                    break
                continue
            group = "диагональ" if criterion in SCREEN_BANDS else "класс" if criterion in SEGMENTS else None
            if group:
                alternatives.setdefault(group, []).append((present, label))
            elif present is not True:
                failures.append(f"{label} — {'нет данных' if present is None else 'условие не выполнено'}.")
        if blocked:
            continue
        for group, checks_in_group in alternatives.items():
            if not any(result is True for result, _ in checks_in_group):
                labels = " / ".join(label for _, label in checks_in_group)
                state = "нет данных" if all(result is None for result, _ in checks_in_group) else "другой вариант"
                failures.append(f"{group.capitalize()}: {state}. Нужно: {labels}.")
        if failures:
            tier = PHONE_TIERS.get(candidate.specs.segment, len(PHONE_TIERS)) if budget is None else 0
            ranked.append((len(failures), candidate.storage_gb < profile.min_storage_gb,
                           tier, price_unknown, bool(over_budget), over_budget, candidate.total_rub,
                           candidate.model_id, candidate.offer_id, Alternative(candidate=candidate, mismatches=failures)))

    result = []
    seen = set()
    for *_, alternative in sorted(ranked, key=lambda row: row[:-1]):
        if alternative.candidate.model_id not in seen:
            seen.add(alternative.candidate.model_id)
            result.append(alternative)
    shortlist = result[:3]
    if budget is not None and len(shortlist) == 3 and all(item.candidate.total_rub > budget for item in shortlist):
        affordable = next((item for item in result if item.candidate.price_reference != "unverified"
                           and item.candidate.total_rub <= budget), None)
        if affordable:
            shortlist[-1] = affordable
    return shortlist
