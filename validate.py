import json
import re
from datetime import date
from pathlib import Path

job = json.loads(Path("briefing.json").read_text(encoding="utf-8"))
day = date.fromisoformat(job["date"])
if day.isoformat() != job["date"]:
    raise ValueError("Invalid episode date")
written = job["written"]
narration = job["narration"]
sections = ["World Affairs & Geopolitics", "Government, Law & Public Policy", "Health, Medicine & Longevity", "Science, Energy & Engineering", "Today's Deep Dive"]
test = job.get("technical_test") is True and job["date"] == "2026-12-01"
minimum, maximum = (60, 250) if test else (2500, 3000)
for label, body in (("written", written), ("narration", narration)):
    count = len(re.sub(r'\[Source\]\(https://[^\s)]+\)', '', body).split())
    if not minimum <= count <= maximum:
        raise ValueError(f"{label} word count {count} outside {minimum} to {maximum}")
    if "\u2014" in body:
        raise ValueError(f"{label} contains prohibited em dash")
    print(f"{label}: {count} words")
if "https://" in narration or "http://" in narration:
    raise ValueError("Narration contains raw links")
if job.get("complete") is not True:
    raise ValueError("Briefing not approved for publication")
if test:
    if "technical test" not in written.lower() or "technical test" not in narration.lower():
        raise ValueError("Test must be explicitly labeled")
    print("One-time technical test validation passed.")
else:
    if job.get("technical_test"):
        raise ValueError("Technical test not permitted for this date")
    headings = [m.group(1).strip().casefold() for m in re.finditer(r"(?m)^#{1,6}[ \t]+([^\n]+)$", written)]
    positions = [headings.index(s.casefold()) if s.casefold() in headings else -1 for s in sections]
    if any(p < 0 for p in positions) or positions != sorted(positions):
        raise ValueError("Missing or misordered section headings")
    sources = job["research_log"]
    for section in sections:
        matches = [x for x in sources if x.get("section")==section and x.get("query") and x.get("url","").startswith("https://") and x.get("publication_date") and x.get("result")]
        if not matches:
            raise ValueError(f"No recorded research source for {section}")
        for source in matches:
            date.fromisoformat(source["publication_date"])
            if source["url"] not in written:
                raise ValueError(f"Source not linked in written briefing: {source['url']}")
    if not isinstance(job["failure_log"], list):
        raise ValueError("Failure log must be a list")
    print("Structural validation passed. Factual accuracy and story deduplication require editorial verification.")
