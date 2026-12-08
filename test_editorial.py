import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from editorial import (
    History, check_paragraphs, check_review, load_history, paragraph_digest,
    paragraphs_from_markdown, plan_sources, tokens,
)
from presentation import SECTIONS

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "test_fixtures/editorial"
CLEAN_PARAGRAPHS = [
    "A coastal council opened a new public shelter after winter floods damaged several community buildings. The council moved its archives upstairs, marked safer pedestrian routes, and appointed volunteers to check on residents during the next storm.",
    "The appeals court sent a procurement dispute back to the trial judge for additional hearings. Both sides will have a chance to present records on the bidding process ahead of a decision on the contract.",
    "A hospital opened an outpatient clinic devoted to improving access to physical therapy. The new location is near the main transit hub and includes private rooms for evaluation and equipment for supervised exercise during recovery.",
    "A marine research team completed an autumn mapping expedition across an offshore canyon. The crew returned with sonar data that could help identify new sampling sites for a planned survey of deep sea habitats along the outer continental shelf.",
    "Engineers began testing a compact electric ferry on a protected lake. The trial will measure energy use and charging times under different conditions before operators commit to a timetable that includes service throughout the winter.",
]


class EditorialTests(unittest.TestCase):
    def test_replay_december_5_to_7(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            shutil.copytree(FIXTURES, directory / "episodes")
            results = {}
            for path in sorted(FIXTURES.glob("*.md")):
                history = load_history(path.stem, directory)
                rows = list(paragraphs_from_markdown(path.read_text()))
                results[path.stem] = check_paragraphs([body for _, body, _ in rows], history)
        self.assertEqual(results["2026-12-05"], [])
        dec6 = results["2026-12-06"]
        dec7 = results["2026-12-07"]
        self.assertEqual(sum("Health" in error for error in dec6), 6)
        self.assertEqual(sum("Health" in error for error in dec7), 6)
        self.assertEqual(sum("Science" in error for error in dec7), 4)
        self.assertEqual(sum("in this episode" in error for error in dec7), 3)

    def test_distinct_reporting_with_shared_words_passes(self):
        first, second = CLEAN_PARAGRAPHS[:2]
        history = History(paragraphs=[("2026-12-05", SECTIONS[0], tokens(first))])
        self.assertEqual(check_paragraphs([second], history), [])

    def test_source_plan_assigns_repeated_urls_once(self):
        title = "A council opened a new shelter after the coastal floods"
        articles = [
            {"id": "S001", "title": title, "url": "https://bbc.co.uk/story?utm_source=rss&at_medium=RSS&at_campaign=rss", "category": SECTIONS[0]},
            {"id": "S002", "title": title, "url": "https://www.bbc.com/story/", "category": SECTIONS[1]},
            {"id": "S003", "title": "Fishing fleet schedules lengthy inspection", "url": "https://npr.org/older", "category": SECTIONS[0]},
        ]
        plan = plan_sources(articles, History(sources={("npr.org", "/older", ())}))
        self.assertEqual([a["id"] for candidates in plan.values() for a in candidates], ["S002"])

    def test_review_rejects_unsupported_citations_and_incomplete_verdicts(self):
        paragraph = {"text": CLEAN_PARAGRAPHS[0], "sources": ["S001"]}
        source = {"url": "https://npr.org/new", "published": "2026-12-07T14:00:00Z"}
        for status in ("unsupported", "repeat"):
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, status):
                check_review({"verdicts": [{"paragraph": 1, "status": status}]},
                             [paragraph], {"S001": source}, SECTIONS[0], set())
        with self.assertRaisesRegex(ValueError, "one verdict"):
            check_review({"verdicts": []}, [paragraph], {"S001": source}, SECTIONS[0], set())

    def test_follow_up_requires_newer_evidence_and_known_prior_date(self):
        paragraph = {"text": CLEAN_PARAGRAPHS[0], "sources": ["S001"]}
        source = {"url": "https://npr.org/new", "published": "2026-12-07T14:00:00Z"}
        review = {"verdicts": [{"paragraph": 1, "status": "new_development",
                               "topic": "Coastal shelter opens", "previous_date": "2026-12-06"}]}
        with self.assertRaisesRegex(ValueError, "No newer dated evidence"):
            check_review(review, [paragraph], {"S001": source}, SECTIONS[0], set())
        with self.assertRaisesRegex(ValueError, "No newer dated evidence"):
            check_review(review, [paragraph], {"S001": {**source, "published": "2026-12-05"}},
                         SECTIONS[0], {"2026-12-06"})
        topics = check_review(review, [paragraph], {"S001": source}, SECTIONS[0], {"2026-12-06"})
        self.assertEqual(topics[0]["paragraph_sha256"], paragraph_digest(paragraph["text"]))

    def test_pre_audio_validator_accepts_short_brief_and_binds_review_to_text(self):
        urls = [f"https://npr.org/story-{i}" for i in range(len(SECTIONS))]

        def job(paragraphs):
            return {
                "date": "2026-12-07",
                "complete": True,
                "written": "\n\n".join(
                    f"## {s}\n\n{p} [Source]({u})" for s, p, u in zip(SECTIONS, paragraphs, urls)),
                "narration": "\n\n".join(f"{s}\n\n{p}" for s, p in zip(SECTIONS, paragraphs)),
                "research_log": [
                    {"section": s, "query": "publisher RSS", "url": u,
                     "publication_date": "2026-12-07", "result": "Published development"}
                    for s, u in zip(SECTIONS, urls)],
                "editorial_topics": [
                    {"section": s, "topic": p.split(".")[0], "sources": [u],
                     "paragraph_sha256": paragraph_digest(p)}
                    for s, p, u in zip(SECTIONS, CLEAN_PARAGRAPHS, urls)],
                "failure_log": [],
            }

        with tempfile.TemporaryDirectory() as tmp:
            def validate(value):
                (Path(tmp) / "briefing.json").write_text(json.dumps(value))
                return subprocess.run([sys.executable, str(ROOT / "validate.py")],
                                      cwd=tmp, capture_output=True, text=True)

            accepted = validate(job(CLEAN_PARAGRAPHS))
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            duplicate = validate(job([CLEAN_PARAGRAPHS[0], *CLEAN_PARAGRAPHS[:-1]]))
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertIn("Editorial duplication", duplicate.stderr)
            altered = validate(job([CLEAN_PARAGRAPHS[0].replace("shelter", "library"), *CLEAN_PARAGRAPHS[1:]]))
            self.assertNotEqual(altered.returncode, 0)
            self.assertIn("Editorial review does not match", altered.stderr)
