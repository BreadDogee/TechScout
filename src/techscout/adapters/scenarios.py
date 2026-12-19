import re


SCENARIO_PATTERNS = {
    "photo_video": r"фото\w*(?:\s*[,и/]\s*|\s+)виде\w*|видео\w*\s+и\s+фото\w*",
    "main_camera": r"\b(?:хорош\w+|лучш\w+|сильн\w+)\s+основ[ауе]\b|основн\w+\s+(?:камер\w+|объектив\w+)",
    "no_throttle": r"\bбез\s+(?:заметн\w+\s+)?(?:трот[т]?л\w*|просад\w+\s+(?:частот|производительност)\w*)",
    "sustained": r"(?:\bреализац\w+\s+процессор\w+\s*,?\s*(?:что?б(?:ы)?\s+)?(?:не\s+)?трот[т]?л\w*|"
                 r"\b(?:без\s+|не\s+)?трот[т]?л\w*|\b(?:длительн|продолжительн)\w+\s+нагруз\w+)",
    "flip": r"\bраскладуш\w*\b|\bскладн\w+\s+(?:вертикальн\w+|flip)\b",
    "foldable": r"\b(?:раскладн|складн)\w+\b",
    "gaming": r"\bигров\w+\b|\bгейминг\w*\b|(?:активн\w+\s+охлажден\w*|встроенн\w+\s+вентилятор\w*)",
    "gaming_general": r"\bдля игр(?:ы)?\b",
    "compact": r"\bкомпакт\w*\b|небольш\w+\s+(?:телефон\w*|смартфон\w*)",
    "pwm": r"\b(?:шим|pwm)\b|\b(?:пульсаци|мерцани)\w*\s+(?:экрана|дисплея)",
    "ram": r"(?:работ\w+|быстродейств\w+|управлен\w+)\s+(?:с\s+)?(?:озу|оперативн\w+\s+памят\w+)|удержан\w+\s+приложен\w+",
    "os_speed": r"быстродейств\w+\s+(?:ос|оболочк\w+)|(?:быстр\w+|плавн\w+)\s+(?:ос|оболочк\w+)",
    "balance": r"\b(?:лучш\w+|отличн\w+|хорош\w+)\s+баланс\b|\bсбалансирован\w+\s+смартфон",
    "video": r"лучш\w+\s+видео\w*|для\s+видеос[ъь]емк\w*|\bвидео[ -]?(?:ультра[ -]?)?флагман\w*",
    "photo": r"лучш\w+\s+фото\w*|фотовозможност\w+|для\s+фото\b|\bфото[ -]?(?:ультра[ -]?)?флагман\w*",
}

SUBJECT_FILTERS = {
    "photo_video": {"main_camera"}, "photo": {"main_camera"}, "video": {"main_camera"},
    "main_camera": {"main_camera"}, "gaming": {"speed", "thermal_stability"},
    "gaming_general": {"speed", "thermal_stability"},
    "sustained": {"speed", "thermal_stability"},
    "no_throttle": {"speed", "thermal_stability"},
    "balance": {"main_camera", "speed"}, "compact": {"screen_compact"},
    "pwm": {"low_pwm"}, "ram": {"ram_management"}, "os_speed": {"os_responsiveness"},
}
SCENARIO_FACTS = {
    "photo_video": {"camera_rating"}, "photo": {"camera_rating"}, "video": {"camera_rating"},
    "main_camera": {"camera_rating"}, "gaming": {"sustained_performance_pct"},
    "gaming_general": {"sustained_performance_pct"},
    "sustained": {"sustained_performance_pct", "cpu_throttle_pct", "active_cooling"},
    "no_throttle": {"sustained_performance_pct", "cpu_throttle_pct", "active_cooling"},
    "pwm": {"pwm_hz", "pwm_modulation_pct"}, "compact": {"screen_inches"},
}


def simple_scenario(text: str):
    cleaned = " ".join(text.casefold().replace("ё", "е").split())
    for name, pattern in SCENARIO_PATTERNS.items():
        match = re.search(pattern, cleaned)
        if not match:
            continue
        rest = cleaned[:match.start()] + " " + cleaned[match.end():]
        rest = re.sub(r"\b(?:у каких|у кого|лучш\w*|лидер\w*|максимальн\w*|сам\w*|маленьк\w*|минимальн\w*|низк\w*|"
                      r"телефон\w*|смартфон\w*|экран\w*|диспле\w*|сейчас|щас|по|для|с|у|"
                      r"возможност\w*|рекомендуй|посоветуй|подбери|покажи|нуж\w*)\b", "", rest)
        if name == "pwm":
            rest = re.sub(r"\b(?:глубин\w*|амплитуд\w*|уров(?:ень|н\w+)|модуляци\w*|минимум)\b", "", rest)
        if not rest.strip(" ?.,!:;—-"):
            return name
    return None


def normalize_scenario(values: dict, text: str):
    cleaned = text.casefold().replace("ё", "е")
    simple = simple_scenario(text)
    explicit = next((name for name, pattern in SCENARIO_PATTERNS.items() if re.search(pattern, cleaned)), None)
    if explicit == "os_speed" and not simple and not re.search(r"лучш|максим", cleaned):
        explicit = None
        if values.get("scenario") == "os_speed":
            values.pop("scenario")
    if explicit == "balance" and re.search(r"камер|автоном", cleaned):
        explicit = None
        if values.get("scenario") == "balance":
            values.pop("scenario")
    preferred = explicit or values.get("scenario")
    if preferred not in SCENARIO_PATTERNS:
        values.pop("scenario", None)
        return
    values["scenario"] = preferred
    if explicit in {"sustained", "no_throttle"}:
        intent = SCENARIO_PATTERNS["sustained"]
        values["unverified_requests"] = [label for label in values.get("unverified_requests") or []
                                          if not re.search(intent, label.casefold().replace("ё", "е"))]
    if simple:
        values.update(budget_rub=None, nfc_required=False, min_storage_gb=0, years=0,
                      unverified_requests=[], fact_filters=[], filters={}, priorities=[])
        return
    filters = values.get("filters") or {}
    values["filters"] = {
        field: choice for field, choice in filters.items()
        if field not in SUBJECT_FILTERS[preferred] or choice.get("mode") == "exclude"
    }
    if not re.search(r"\d\s*(?:%|гц|дюйм|[″\"])", cleaned):
        blocked = SCENARIO_FACTS.get(preferred, set())
        values["fact_filters"] = [fact for fact in values.get("fact_filters") or [] if fact.get("fact") not in blocked]
