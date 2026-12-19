from pathlib import Path


required = ("requirements", "process", "roadmap", "user-story-map", "customer-journey-map")
missing = [name for name in required if not Path(f"docs/{name}.md").is_file()]
if missing:
    raise SystemExit("Missing project documents: " + ", ".join(missing))

for path in sorted(Path("docs").rglob("*.md")):
    if path.stat().st_size == 0:
        raise SystemExit(f"Empty documentation file: {path}")
    path.read_text(encoding="utf-8")
    print(path)
