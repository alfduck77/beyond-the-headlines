"""Regressions for deterministic desk ownership and partial recovery."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from test_story_recovery import load_pipeline
from editorial import History, paragraph_digest
from presentation import SECTIONS


def article(i, desk, cluster, priority=1):
    return {"id": f"S{i:03}", "title": f"Story {i}", "url": f"https://example.org/{i}",
            "published": "2026-12-18", "publisher": f"Publisher {i}", "body": "Evidence",
            "category": desk, "eligible_sections": [desk], "story_cluster": cluster,
            "deep_topic": cluster, "priority": priority}


def label(i, **fields):
    return {"lead": f"S{i:03}", "event": f"subject {i}|announces|development {i}",
            "blurb": f"Development {i}", "same_event_as": "",
            "angles": [], **fields}


class RedesignTests(unittest.TestCase):
    def test_partial_labels_are_retried_without_reassigning_or_redoing_valid(self):
        p = load_pipeline()
        world, government, health, science, deep = SECTIONS
        plan = {world: [article(1, world, 1), article(2, world, 2, 5)],
                government: [article(3, government, 3)], health: [article(4, health, 4)],
                science: [article(5, science, 5)],
                deep: [article(6, deep, 6), article(7, deep, 6)]}
        client = Mock()
        calls = []
        def generate(**kwargs):
            payload = json.loads(kwargs["contents"].split("Return only JSON.\n", 1)[1])
            ids = [o["lead"] for o in payload["options"]]
            calls.append(ids)
            rows = [label(int(s[1:])) for s in ids]
            if ids == ["S002", "S001"]:
                rows[0]["section"] = government  # cannot change Python ownership
                rows[1]["event"] = "invalid"
            if payload["desk"] == deep:
                rows[0]["angles"] = ["Announcement", "History", "Implications"]
            return SimpleNamespace(text=json.dumps({"events": rows}))
        client.generate_content.side_effect = generate
        with tempfile.TemporaryDirectory() as tmp, patch.object(p.types, "GenerateContentConfig", create=True):
            path = Path(tmp) / "labels.json"
            _, result = p.research_rundown(client, ["first", "second"], plan, [], path, {})
            self.assertEqual(calls[:2], [["S002", "S001"], ["S001"]])
            self.assertEqual([s["sources"] for s in result[world]], [["S002"], ["S001"]])
            self.assertEqual([s["sources"] for s in result[government]], [["S003"]])
            before = len(calls)
            p.research_rundown(client, ["first", "second"], plan, [], path, {})
            self.assertEqual(len(calls), before)

    def test_invalid_label_cannot_discard_other_desks(self):
        p = load_pipeline()
        plan = {desk: [article(i, desk, i)] for i, desk in enumerate(SECTIONS, 1)}
        client = Mock()
        client.generate_content.side_effect = [
            SimpleNamespace(text=json.dumps({"events": [label(1, event="invalid")]})),
            SimpleNamespace(text="[]"),
            *[SimpleNamespace(text=json.dumps({"events": [label(i)]})) for i in (2, 3, 4)],
            SimpleNamespace(text=json.dumps({"events": [label(5, angles=["One", "Two", "Three"])]})),
        ]
        report = {}
        with patch.object(p.types, "GenerateContentConfig", create=True):
            _, result = p.research_rundown(client, ["first", "second"], plan, [], report=report)
        self.assertEqual(result[SECTIONS[0]], [])
        self.assertTrue(all(result[desk] for desk in SECTIONS[1:]))
        self.assertEqual(report["unlabeled_options"], ["S001"])

    def test_duplicate_or_invalid_label_is_not_approved(self):
        p = load_pipeline()
        self.assertEqual(p.valid_event_labels([label(1), label(1), label(2)], {"S001","S002"},
                                              {"S001","S002"}, False), {"S002": label(2)})
        self.assertEqual(p.valid_event_labels([label(1, angles=["same"]*3)], {"S001"}, {"S001"}, True), {})

    def test_request_budget_prevents_more_calls(self):
        p = load_pipeline()
        sdk = Mock()
        with patch.object(p.time, "sleep"):
            paced = p.PacedGemini(sdk, max_calls=1)
            paced.generate_content(contents="one")
            with self.assertRaisesRegex(p.GeminiBlocked, "budget"):
                paced.generate_content(contents="two")
        self.assertEqual(sdk.generate_content.call_count, 1)

    def test_one_correction_then_alternate_no_repeat_retry(self):
        p = load_pipeline()
        desk = SECTIONS[0]
        stories = [{"sources": [f"S{i:03}"], "alternate": i > 2} for i in range(1, 4)]
        sources = {f"S{i:03}": article(i, desk, i) for i in range(1, 4)}
        written = []
        def draft(client, model, section, story, evidence, target, kept):
            sid = story["sources"][0]
            written.append((sid, bool(story.get("correction"))))
            return [{"text": " ".join([f"word{sid} other{sid} extra{sid}"]*24), "sources":[sid]}]
        def review(client, model, section, paragraphs, sources, history, accepted, *args):
            result = []
            for row in paragraphs:
                sid = row["sources"][0]
                if sid == "S001":
                    result.append((None, "repeat", True))
                elif sid == "S002" and (sid, True) not in written:
                    result.append((None, "Unsupported claim", False))
                else:
                    result.append(({"topic": sid, "section": desk, "sources":[sources[sid]["url"]],
                                    "paragraph_sha256": paragraph_digest(row["text"])}, "", False))
            return result
        with tempfile.TemporaryDirectory() as tmp, patch.object(p, "draft_story", side_effect=draft), \
                patch.object(p, "review_saved_draft", side_effect=review):
            result = p.draft_assigned_section(object(), ["a","b"], desk, 500, 100, stories, sources,
                                               History(), [], Path(tmp), {"attempts":[]}, lambda: None)
        self.assertEqual(written, [("S001",False),("S002",False),("S002",True),("S003",False)])
        self.assertEqual([row["sources"][0] for row, _ in result], ["S002","S003"])


if __name__ == "__main__":
    unittest.main()
