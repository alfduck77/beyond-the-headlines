"""Exercise story recovery without a Gemini key or network access."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

from editorial import History, paragraph_digest

SECTION = "World Affairs & Geopolitics"


def load_pipeline():
    sdk = ModuleType("google.genai")
    sdk.types = SimpleNamespace()
    sdk.errors = SimpleNamespace(APIError=ConnectionError)
    google = ModuleType("google")
    google.genai = sdk
    spec = importlib.util.spec_from_file_location(
        "offline_story_pipeline", Path(__file__).with_name("research_briefing.py"))
    pipeline = importlib.util.module_from_spec(spec)
    with patch.dict("sys.modules", {"google": google, "google.genai": sdk}):
        spec.loader.exec_module(pipeline)
    return pipeline


class StoryRecoveryTests(unittest.TestCase):
    def test_permanent_api_failures_are_not_retried(self):
        pipeline = load_pipeline()
        for code, details, message in [
            (400, "API_KEY_INVALID", "credentials"),
            (401, "", "credentials"),
            (429, "GenerateRequestsPerDayPerProject", "quota"),
        ]:
            with self.subTest(code=code, details=details), self.assertRaisesRegex(pipeline.GeminiBlocked, message):
                pipeline.retryable_gemini_error(SimpleNamespace(code=code, details=details))
        for code, details in [(429, ""), (429, "GenerateRequestsPerMinutePerProject"), (503, ""), (504, "")]:
            self.assertTrue(pipeline.retryable_gemini_error(SimpleNamespace(code=code, details=details)))
        self.assertFalse(pipeline.retryable_gemini_error(SimpleNamespace(code=404)))
        self.assertTrue(pipeline.retryable_gemini_error(pipeline.TransportError("timeout")))

    def test_saved_review_retries_only_temporary_responses(self):
        pipeline = load_pipeline()

        class ProviderError(Exception):
            def __init__(self, code):
                self.code = code

        paragraphs = [{"text": "A saved paragraph", "sources": ["S001"]}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.json"
            with patch.object(pipeline.genai.errors, "APIError", ProviderError), \
                    patch.object(pipeline, "review_section", side_effect=[ProviderError(503), ["approved"]]) as review, \
                    patch.object(pipeline.time, "sleep"):
                entry = {}
                args = (object(), "gemini", SECTION, paragraphs, {}, History(), [], path, "test", entry)
                self.assertEqual(pipeline.review_saved_draft(*args), ["approved"])
                self.assertEqual(review.call_count, 2)
                self.assertEqual(review.call_args_list[0], review.call_args_list[1])
                self.assertEqual(entry["review_retries"], [503])
                self.assertFalse(path.exists())
                review.reset_mock(side_effect=True)
                review.side_effect = ProviderError(429)
                review.side_effect.details = "GenerateRequestsPerDayPerProject"
                with self.assertRaisesRegex(pipeline.GeminiBlocked, "quota"):
                    pipeline.review_saved_draft(*args)
                self.assertEqual(review.call_count, 1)
                self.assertEqual(json.loads(path.read_text())["paragraphs"], paragraphs)

    def test_request_pacing_and_single_61_second_retry(self):
        pipeline = load_pipeline()

        class RateLimit(Exception):
            code = 429

        models = Mock()
        models.generate_content.side_effect = ["first", RateLimit(), "second", RateLimit(), RateLimit()]
        clock = [0]
        pauses = []

        def sleep(delay):
            pauses.append(delay)
            clock[0] += delay

        with patch.object(pipeline.genai.errors, "APIError", RateLimit), \
                patch.object(pipeline.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(pipeline.time, "sleep", side_effect=sleep):
            paced = pipeline.PacedGemini(models)
            self.assertEqual(paced.generate_content(contents="first"), "first")
            self.assertEqual(paced.generate_content(contents="second"), "second")
            with self.assertRaisesRegex(pipeline.GeminiBlocked, "61-second"):
                paced.generate_content(contents="third")
        self.assertEqual(pauses, [6, 61, 6, 61])
        self.assertEqual([call.kwargs["contents"] for call in models.generate_content.call_args_list],
                         ["first", "second", "second", "third", "third"])

    def test_retry_loads_approved_story_and_reviews_saved_draft(self):
        pipeline = load_pipeline()
        stories = [
            {"story": title, "sources": [sid], "alternate": number > 0}
            for number, (sid, title) in enumerate(
                [("S001", "Flood response"), ("S002", "Rail disruption"), ("S003", "Budget meeting")])
        ]
        evidence = {
            story["sources"][0]: {"body": story["story"], "url": f"https://example.com/{i}"}
            for i, story in enumerate(stories)
        }
        drafts = {
            "S001": " ".join(["flood shelter volunteers shoreline county rainfall"] * 9),
            "S002": " ".join(["train tracks sensors bridge station operators transit"] * 9),
            "S003": " ".join(["council budget levies officials finance revenue"] * 9),
        }

        def draft(client, model, section, story, sources, target, kept):
            sid, = story["sources"]
            self.assertEqual(set(sources), {sid})
            return [{"text": drafts[sid], "sources": [sid]}]

        def review(client, model, section, paragraphs, sources, history, accepted, *args):
            verdicts = []
            for p in paragraphs:
                sid, = p["sources"]
                if sid == "S002" and interrupt:
                    raise KeyboardInterrupt
                self.assertNotEqual(sid, "S001" if not interrupt else "")
                verdicts.append(({
                    "topic": sid, "section": section, "paragraph_sha256": paragraph_digest(p["text"]),
                    "sources": [sources[sid]["url"]],
                }, "", False))
            return verdicts

        with tempfile.TemporaryDirectory() as tmp, patch.object(pipeline, "draft_story", side_effect=draft) as writer, \
                patch.object(pipeline, "review_saved_draft", side_effect=review):
            directory = Path(tmp)
            args = (object(), ["test-model"], SECTION, 500, 100,
                    stories, evidence, History(), [], directory)
            interrupt = True
            with self.assertRaises(KeyboardInterrupt):
                pipeline.draft_assigned_section(*args, {"attempts": []}, lambda: None)
            self.assertIn("approved", json.loads((directory / "story-S001.json").read_text()))
            self.assertIn("draft", json.loads((directory / "story-S002.json").read_text()))
            interrupt = False
            writer.reset_mock()
            report = {"attempts": []}
            result = pipeline.draft_assigned_section(*args, report, lambda: None)
            writer.assert_not_called()
            self.assertEqual(report["restored_stories"], ["S001"])
            self.assertEqual([p["sources"] for p, _ in result], [["S001"], ["S002"]])
