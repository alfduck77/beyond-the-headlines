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

    def _sample_plan(self):
        from presentation import SECTIONS
        plan = {}
        idx = 1
        for section in SECTIONS:
            count = 2 if section == SECTIONS[-1] else 4
            plan[section] = []
            for n in range(1, count + 1):
                plan[section].append({
                    "id": f"S{idx:03}",
                    "title": f"{section} headline {n}",
                    "url": f"https://example.org/{idx}",
                    "publisher": f"pub{n}.org",
                    "published": "2026-12-18",
                    "category": section,
                    "story_cluster": idx,
                    "deep_topic": n if section == SECTIONS[-1] else 0,
                    "eligible_sections": [section],
                    "summary": f"Summary for {section} story {n}.",
                })
                idx += 1
        return plan

    def _labels_for_plan(self, plan):
        from presentation import SECTIONS
        labels = []
        for section, rows in plan.items():
            for row in rows:
                sid = row["id"]
                labels.append({
                    "lead": sid,
                    "blurb": f"Concise summary for {sid}",
                    "event": f"Subject {sid}|reports update|detail {sid}",
                    "same_event_as": "",
                    "angles": ["First angle", "Second angle", "Third angle"] if section == SECTIONS[-1] else [],
                })
        return labels

    def test_rundown_normalizes_misassigned_duplicate_and_overlong_blurb(self):
        pipeline = load_pipeline()
        from presentation import SECTIONS
        from editorial import episode_assignments
        plan = self._sample_plan()
        world, gov = SECTIONS[0], SECTIONS[1]
        world_lead = plan[world][0]["id"]
        gov_lead = plan[gov][0]["id"]
        # Mirror Dec 17-18 slips: wrong eligible section, duplicate lead, short desk.
        bad_picks = [
            {"lead": world_lead, "section": gov},
            {"lead": gov_lead, "section": gov},
            {"lead": gov_lead, "section": gov},
            {"lead": "S999", "section": world},
        ]
        cleaned = pipeline.normalize_rundown_selection(plan, bad_picks)
        _, rundown = episode_assignments(plan, cleaned)
        self.assertEqual(len(rundown[world]), 4)
        self.assertEqual(len(rundown[gov]), 4)
        self.assertEqual(len(rundown[SECTIONS[-1]]), 2)

        raw_labels = self._labels_for_plan(plan)
        raw_labels[0]["blurb"] = " ".join(["word"] * 28)
        raw_labels[0]["angles"] = []
        raw_labels.append(dict(raw_labels[0]))
        normalized = pipeline.normalize_event_labels(raw_labels)
        self.assertEqual(len(normalized), len(raw_labels) - 1)
        self.assertEqual(len(normalized[0]["blurb"].split()), 22)

    def test_research_rundown_falls_back_to_checkpointed_per_desk_labeling(self):
        pipeline = load_pipeline()
        from presentation import SECTIONS
        plan = self._sample_plan()
        labels_by_lead = {row["lead"]: row for row in self._labels_for_plan(plan)}
        calls = []

        class ProviderError(Exception):
            def __init__(self, code):
                self.code = code

        def fake_generate(model, contents, config):
            calls.append(model)
            if "Return assignments in priority order" in contents:
                # Simulate Dec 16-18 global failures: invalid JSON then 503/504.
                if model == "m1":
                    return SimpleNamespace(text='{"assignments": [unterminated')
                raise ProviderError(503)
            # Per-desk fallback returns only that desk's options.
            payload = json.loads(contents.split("Return only JSON. Do not write the script.\n", 1)[1])
            events = [labels_by_lead[opt["lead"]] for opt in payload["options"]]
            return SimpleNamespace(text=json.dumps({"events": events}))

        client = SimpleNamespace(generate_content=fake_generate)
        fake_types = SimpleNamespace(GenerateContentConfig=lambda **kwargs: kwargs)
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(pipeline.genai.errors, "APIError", ProviderError), \
                patch.object(pipeline, "types", fake_types), \
                patch.object(pipeline.time, "sleep"):
            cache_dir = Path(tmp)
            assigned, rundown = pipeline.research_rundown(client, ["m1", "m2"], plan, [], cache_dir=cache_dir)
            self.assertEqual(sum(len(rows) for rows in rundown.values()), 18)
            self.assertEqual(len(rundown[SECTIONS[-1]]), 2)
            saved_files = sorted(p.name for p in cache_dir.glob("desk-labels-*.json"))
            self.assertEqual(len(saved_files), 5)

            # Second call to fallback_desk_rundown should reuse all 5 desk checkpoints with 0 API calls.
            calls.clear()
            assigned2, rundown2 = pipeline.fallback_desk_rundown(client, ["m1", "m2"], plan, [], cache_dir=cache_dir)
            self.assertEqual(calls, [])
            self.assertEqual(rundown2, rundown)
            self.assertEqual(len(assigned2[SECTIONS[0]]), 4)

    def test_research_rundown_propagates_permanent_gemini_blocked(self):
        pipeline = load_pipeline()
        plan = self._sample_plan()

        class ProviderError(Exception):
            code = 401
            details = "API_KEY_INVALID"

        client = SimpleNamespace(generate_content=Mock(side_effect=ProviderError()))
        fake_types = SimpleNamespace(GenerateContentConfig=lambda **kwargs: kwargs)
        with patch.object(pipeline.genai.errors, "APIError", ProviderError), \
                patch.object(pipeline, "types", fake_types):
            with self.assertRaises(pipeline.GeminiBlocked):
                pipeline.research_rundown(client, ["m1", "m2"], plan, [])
        self.assertEqual(client.generate_content.call_count, 1)

    def test_request_budget_exhaustion_blocks_further_calls(self):
        pipeline = load_pipeline()
        models = Mock()
        models.generate_content.side_effect = ["ok1", "ok2"]
        with patch.object(pipeline.time, "sleep"):
            paced = pipeline.PacedGemini(models, max_calls=2)
            self.assertEqual(paced.generate_content(contents="one"), "ok1")
            self.assertEqual(paced.generate_content(contents="two"), "ok2")
            with self.assertRaisesRegex(pipeline.GeminiBlocked, "budget exhausted"):
                paced.generate_content(contents="three")
        self.assertEqual(paced.calls, 2)
        self.assertEqual(models.generate_content.call_count, 2)

    def test_write_step_summary_formats_diagnostics_and_audio(self):
        from write_step_summary import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            diag = root / "diag.json"
            audio = root / "audio.json"
            briefing = root / "briefing.json"
            diag.write_text(json.dumps({
                "date": "2026-12-19",
                "validated": True,
                "model_calls": 34,
                "model_call_limit": 55,
                "rundown_mode": "per_desk_fallback",
                "word_count": 2610,
                "short_edition": False,
                "overview": "accepted",
                "approved_sections": {"World Affairs & Geopolitics": 510},
                "research": {"feeds": [{"status": "ok", "url": "https://a.example/rss"},
                                       {"status": "error", "url": "https://b.example/rss", "error": "403"}]},
                "extraction_errors": {"sciencenews.org": 2},
            }))
            audio.write_text(json.dumps({
                "chunks": 52, "duration_seconds": 910.4, "size_bytes": 10924000, "render_seconds": 360.2,
            }))
            briefing.write_text(json.dumps({
                "research_log": [{"section": "Today's Deep Dive", "result": "Deep Dive Title"}],
            }))
            text = build_summary(diag, audio, briefing)
            self.assertIn("34/55", text)
            self.assertIn("per_desk_fallback", text)
            self.assertIn("sciencenews.org", text)
            self.assertIn("Deep Dive Title", text)
            self.assertIn("910.4s", text)

