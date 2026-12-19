import re
from urllib.parse import urlsplit


EDITORIAL_LABS = {"notebookcheck.net", "notebookcheck-cn.com", "chinamobilemag.de", "3elife.net",
                  "gsmarena.com", "ixbt.com", "ithome.com", "computerbase.de"}
STRESS_QUERY = "CPU Throttling Test sustained performance 3DMark Wild Life Stress Test stability CPU 降频 实测"


def tested_edition(text):
    phrases = {
        "cn": r"\b(?:our|tested|review(?:ed)?|test unit)\b.{0,45}\b(?:china|chinese) version\b|"
              r"(?:测试机|评测机|本次测试).{0,35}(?:国行|中国版)|(?:тест|обзор)\w*.{0,30}китайск\w+ верси",
        "global": r"\b(?:our|tested|review(?:ed)?|test unit)\b.{0,45}\b(?:global|international) version\b|"
                  r"(?:测试机|评测机|本次测试).{0,35}(?:国际版|全球版)|(?:тест|обзор)\w*.{0,30}глобальн\w+ верси",
    }
    found = [region for region, pattern in phrases.items() if re.search(pattern, text, re.I)]
    return found[0] if len(found) == 1 else None


def stress_measurements(source, name, matches_model):
    host = (urlsplit(source.url).hostname or "").removeprefix("www.")
    if not (host in EDITORIAL_LABS and source.kind == "review" and source.fetched
            and matches_model(name, source.title)):
        return {}
    found = {}
    text = " ".join(source.text.split())
    cpu = re.search(
        r"\bCPU Throttl(?:ing|e) Test(?:(?!\bGPU\b).){0,180}?\b15[ -]min"
        r"[^.%]{0,80}?(?:auf|to|до)\s+(\d{1,3}(?:[.,]\d+)?)\s*%", text, re.I,
    )
    if cpu and 0 < (amount := float(cpu[1].replace(",", "."))) <= 100:
        found.update(cpu_throttle_pct=amount, cpu_test_source_url=source.url)
    if host.startswith("notebookcheck"):
        lines = source.text.splitlines()
        for index, line in enumerate(lines):
            if line.strip() != "Wild Life Stress Test Stability":
                continue
            for position in range(index + 1, min(index + 16, len(lines))):
                entry = lines[position]
                if "Stress Test" in entry:
                    break
                if matches_model(name, entry):
                    percent = re.search(r"(?<![+\d])(\d{1,3}(?:[.,]\d+)?)\s*%", entry)
                    if not percent and position + 1 < len(lines):
                        percent = re.match(r"(\d{1,3}(?:[.,]\d+)?)\s*%", lines[position + 1])
                    if percent and (amount := float(percent[1].replace(",", "."))) <= 100:
                        found.update(sustained_performance_pct=amount, stress_test_source_url=source.url)
                        break
    return found
