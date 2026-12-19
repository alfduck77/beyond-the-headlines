import json
import re
from datetime import date
from pathlib import Path

from editorial import (
    MIN_PARAGRAPH_WORDS, check_paragraphs, cross_desk_repeat, episode_word_bounds, load_history,
    paragraph_digest, paragraphs_from_markdown, possible_follow_ups, repeated_review_topic,
)
from presentation import SECTIONS
from event_register import verify_registered_story
from research_pipeline import source_key

job = json.loads(Path("briefing.json").read_text(encoding="utf-8"))
day = date.fromisoformat(job["date"])
if day.isoformat() != job["date"]:
    raise ValueError("Invalid episode date")
written = job["written"]
narration = job["narration"]
sections = SECTIONS
test = job.get("technical_test") is True and job["date"] == "2026-12-01"
reviewed = job.get("editorial_topics")
minimum, maximum = episode_word_bounds(job)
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
    if any(p < 0 for p in positions) or positions != sorted(positions) or any(headings.count(s.casefold()) != 1 for s in sections):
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
    rows = list(paragraphs_from_markdown(written))
    history = load_history(job["date"])
    repeats = check_paragraphs([body for _, body, _ in rows], history)
    if repeats:
        raise ValueError("Editorial duplication: " + "; ".join(repeats))
    if job.get("story_register") is not None and (
            not isinstance(job["story_register"], dict) or not job["story_register"] or not reviewed):
        raise ValueError("Story register requires completed editorial review")
    if reviewed is not None:
        if not isinstance(reviewed, list) or len(reviewed) != len(rows):
            raise ValueError("Missing editorial review for story paragraphs")
        reconstructed = "\n\n".join(
            "\n\n".join([section] + [body for label, body, _ in rows if label == section])
            for section in sections
        )
        if reconstructed != narration:
            raise ValueError("Written and spoken story paragraphs differ")
        for section in sections:
            if not any(label == section for label, _, _ in rows):
                raise ValueError(f"No reviewed story for {section}")
        used_by_section = {}
        seen_desks = []
        deep_topics = []
        register = job.get("story_register")
        if register is None and any(isinstance(v, dict) and "event" in v for v in reviewed):
            raise ValueError("Missing story register")
        registered_used = set()
        past_events = {t["event"] for t in history.topics if t.get("event")}
        prior_matches = possible_follow_ups([{"text": body} for _, body, _ in rows], history)
        for index, ((section, body, urls), verdict) in enumerate(zip(rows, reviewed), 1):
            if len(body.split()) < MIN_PARAGRAPH_WORDS or not urls:
                raise ValueError(f"Missing substantive paragraph or evidence in {section}")
            if (not isinstance(verdict, dict) or section != verdict.get("section")
                    or not verdict.get("topic") or urls != verdict.get("sources")
                    or paragraph_digest(body) != verdict.get("paragraph_sha256")):
                raise ValueError(f"Editorial review does not match the paragraph in {section}")
            if register is not None:
                verify_registered_story(section, urls, verdict, register, registered_used, past_events)
            match = prior_matches.get(index)
            if match and (match["embedded"] or verdict.get("previous_date") != match["date"]):
                raise ValueError(f"Repeated reporting from {match['date']} in {section}")
            if section == sections[-1]:
                if repeated_review_topic(verdict, deep_topics):
                    raise ValueError("Deep Dive repeats a reviewed topic using the same evidence")
                deep_topics.append(verdict)
            previous = cross_desk_repeat(body, section, seen_desks)
            if previous:
                raise ValueError(f"Repeated reporting across {previous} and {section}")
            seen_desks.append((section, body))
            for url in urls:
                key = source_key(url)
                if key in history.sources:
                    raise ValueError(f"Previously used evidence in {section}")
                if used_by_section.setdefault(key, section) != section:
                    raise ValueError(f"Evidence repeated across sections: {url}")
    print("Briefing passed structural and repetition checks.")
