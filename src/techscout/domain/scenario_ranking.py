from .models import Candidate, RequestMatch


def scenario_quality(c: Candidate, scenario: str) -> tuple:
    s = c.specs
    photo = s.photo_quality or min(90, (s.camera_rating or 0) - (2 if s.camera_rating_estimated else 0))
    video = (s.video_quality or 0) * 20
    performance = min(115, (s.antutu_11 or 0) // 43_000) or (s.speed or 0) * 17
    battery = min(110, (s.endurance_minutes or 0) // 25)
    compact = s.screen_inches is not None and s.screen_inches <= 6.4 and not s.form_factor
    shell = (s.os_skin or "").casefold().replace(" ", "")
    if scenario == "photo_video":
        return (bool(s.photo_note or s.video_note), min(photo, video) + (photo + video) / 3)
    if scenario == "photo":
        return (bool(s.photo_note or photo > 0), photo)
    if scenario == "video":
        return (bool(video), video, photo)
    if scenario == "main_camera":
        return (bool(s.photo_note or s.main_camera), (s.main_camera or 0) * 15 + photo / 3)
    if scenario == "no_throttle":
        return (s.cpu_throttle_pct == 100 and bool(s.cpu_test_source_url)
                and s.sustained_performance_pct in {None, 100}, performance)
    if scenario == "sustained":
        cpu = s.cpu_throttle_pct
        gpu = s.sustained_performance_pct
        return (bool(cpu is not None or gpu is not None or performance or s.active_cooling or s.thermal_test_note),
                cpu is not None, cpu or 0, bool(s.thermal_test_note or s.stress_test_source_url),
                gpu is not None, gpu or 0, s.active_cooling is True, performance)
    if scenario in {"flip", "foldable"}:
        return (s.form_factor == "flip" or (scenario == "foldable" and s.form_factor == "book"),
                photo + battery + performance, s.screen_inches or 0)
    if scenario in {"gaming", "gaming_general"}:
        stability = s.sustained_performance_pct
        if stability is None and s.thermal_stability is not None:
            stability = s.thermal_stability * 20
        qualified = s.active_cooling is True or (scenario == "gaming_general" and bool(performance))
        return (qualified, s.active_cooling is True,
                performance * 0.72 + (stability if stability is not None else 45) * 0.4,
                s.sustained_performance_pct is not None)
    if scenario == "balance":
        if not battery and s.wifi_endurance_minutes:
            battery = min(90, s.wifi_endurance_minutes // 20)
        price_bonus = (25 - min(25, int(c.total_rub) // 5500)) if c.price_reference == "ozon" else 0
        return (bool(performance or battery or photo), (photo + battery + performance) / 3 + price_bonus)
    if scenario == "compact":
        return (compact, performance + photo, -(s.screen_inches or 10))
    if scenario == "pwm":
        depth = s.pwm_modulation_pct
        return (depth is not None or s.pwm_hz is not None, depth is not None, -(depth or 0), s.pwm_hz or 0)
    if scenario in {"ram", "os_speed"}:
        origin = shell.startswith("originos")
        known = origin or (scenario == "os_speed" and shell.startswith("coloros"))
        premium = s.segment in {"ultra_flagship", "flagship"}
        return (known, premium, origin, performance, c.ram_gb or 0)
    return (False,)


def scenario_details(c: Candidate, scenario: str | None) -> tuple[list[RequestMatch], list[str]]:
    s = c.specs
    facts, tradeoffs = [], []
    if scenario in {"photo", "main_camera", "photo_video"}:
        if s.photo_note:
            facts.append(RequestMatch(label="Основная камера" if scenario == "main_camera" else "Фото", value=s.photo_note))
        elif scenario == "photo_video":
            tradeoffs.append("Для сравнения фото по объективам не хватает проверенных данных.")
    if scenario in {"video", "photo_video"}:
        if s.video_note and (s.video_quality or 0) >= 4:
            facts.append(RequestMatch(label="Видео", value=s.video_note))
        else:
            tradeoffs.append(s.video_note or "Нет сопоставимых данных о видео для этой версии.")
    if scenario in {"gaming", "gaming_general", "sustained", "no_throttle", "balance"}:
        if s.chipset:
            facts.append(RequestMatch(label="Производительность", value=s.chipset))
        if scenario in {"gaming", "gaming_general", "sustained", "no_throttle"}:
            if s.active_cooling is True:
                facts.append(RequestMatch(label="Охлаждение", value="Встроенный вентилятор",
                                          source_url=s.active_cooling_source_url))
            elif s.active_cooling is False:
                tradeoffs.append("Пассивное охлаждение. Встроенного вентилятора нет.")
            if s.cpu_throttle_pct is not None:
                retained = f"{s.cpu_throttle_pct:g}".replace(".", ",")
                facts.append(RequestMatch(label="CPU Throttling Test · 15 минут",
                                          value=f"Сохранил {retained}% пиковой производительности.",
                                          source_url=s.cpu_test_source_url))
            if s.thermal_test_note:
                facts.append(RequestMatch(label="Результат другого теста", value=s.thermal_test_note,
                                          source_url=s.thermal_test_source_url))
            if s.sustained_performance_pct is not None:
                facts.append(RequestMatch(label="GPU · 3DMark Wild Life Stress Test",
                                          value=f"{s.sustained_performance_pct:g}% стабильности".replace(".", ","),
                                          source_url=s.stress_test_source_url))
        elif s.photo_note:
            facts.append(RequestMatch(label="Фото", value=s.photo_note))
    if scenario == "compact" and s.screen_inches:
        facts.append(RequestMatch(label="Диагональ", value=f"{s.screen_inches:g}″".replace(".", ",")))
    if scenario in {"flip", "foldable"} and s.form_factor:
        facts.append(RequestMatch(label="Формат", value="Раскладушка" if s.form_factor == "flip" else "Книжка"))
    if scenario in {"os_speed", "ram"} and s.os_skin:
        facts.append(RequestMatch(label="Оболочка", value=s.os_skin))
        if scenario == "ram":
            tradeoffs.append("Подобрано по оболочке OriginOS. Сопоставимого теста удержания приложений в каталоге нет.")
        else:
            tradeoffs.append("Подобрано по оболочке и классу модели. Скорость интерфейса отдельно не измерялась.")
    if scenario == "pwm":
        if s.pwm_modulation_pct is not None:
            facts.append(RequestMatch(label="Глубина модуляции", source_url=s.pwm_source_url,
                                      value=s.pwm_note or f"{s.pwm_modulation_pct:g}%".replace(".", ",")))
        if s.pwm_hz:
            facts.append(RequestMatch(label="Заявленная частота ШИМ", value=f"до {s.pwm_hz} Гц"))
        if s.pwm_note and s.pwm_modulation_pct is None:
            tradeoffs.append(s.pwm_note)
        if s.pwm_modulation_pct is None:
            tradeoffs.append("Известна частота. Глубина пульсации при разной яркости пока не подтверждена.")
    return facts, tradeoffs
