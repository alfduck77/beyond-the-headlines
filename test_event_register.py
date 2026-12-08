import unittest

from presentation import SECTIONS
from event_register import create_register, link_event_keys, verify_registered_story


class EventRegisterTests(unittest.TestCase):
    def test_reserves_deep_dive_and_groups_complementary_coverage(self):
        def article(i, title, **fields):
            return {"id": f"S{i:03}", "title": title, "url": f"https://example.org/story/{i}",
                    "published": "2026-12-08", **fields}

        world, government, health, science, deep = SECTIONS
        plan = {
            world: [article(1, "Syrians celebrate two years since Assad's ouster",
                            body="Internally displaced people have returned."),
                    article(2, "Nearly four million Syrians return home two years after transition",
                            body="Internally displaced people have returned.")],
            government: [article(3, "AOC puts White House ambitions on hold with safer bet on Senate run"),
                         article(4, "Council approves city budget")],
            health: [article(5, "Hospital opens urgent care clinic")],
            science: [article(6, "NASA publishes lunar map")],
            deep: [article(7, "German state elects a premier"), article(8, "Ocasio-Cortez to run for Senate")],
        }
        rundown = {section: [{"sources": [a["id"]], "story": a["title"], "alternate": False}
                              for a in articles] for section, articles in plan.items()}
        events = [
            "Syria|marks political transition|second anniversary",
            "Syria|reports displacement returns|second anniversary",
            "AOC|announces candidacy|2028 New York Senate",
            "City council|adopts budget|fiscal 2027",
            "County hospital|opens clinic|urgent care",
            "NASA|publishes map|Moon north pole",
            "Saxony-Anhalt|elects premier|2026",
            "Alexandria Ocasio-Cortez|announces candidacy|2028 New York Senate",
        ]
        labels = [{
            "lead": f"S{i:03}", "blurb": value.replace("|", " "), "event": value,
            "angles": ["Announcement", "Political background", "What happens next"] if i >= 7 else [],
        } for i, value in enumerate(events, 1)]
        _, result = create_register(plan, rundown, labels, [])
        self.assertEqual([s["sources"] for s in result[world]], [["S001", "S002"]])
        self.assertEqual([s["sources"] for s in result[government]], [["S004"]])
        self.assertEqual([s["sources"] for s in result[deep]], [["S007"], ["S008", "S003"]])
        self.assertEqual(len({s["event"] for stories in result.values() for s in stories}), 6)
        # Same event from another day is barred even with a new link, but a
        # subsequent court decision on that subject has a different action.
        with self.assertRaisesRegex(ValueError, "section without fresh"):
            create_register(plan, rundown, labels, [{"event": events[5]}])
        labels[5]["event"] = "NASA|announces correction|Moon north pole map"
        _, follow_up = create_register(plan, rundown, labels, [{"event": events[5]}])
        self.assertIn("announces correction", follow_up[science][0]["event"])

    def test_gemini_duplicate_chains_and_cycles_form_one_group(self):
        labels = {
            "S001": {"event": "first", "same_event_as": "S002"},
            "S002": {"event": "second", "same_event_as": "S003"},
            "S003": {"event": "third", "same_event_as": "S001"},
            "S004": {"event": "unrelated", "same_event_as": "unknown"},
        }
        keys = {label["event"]: label["event"] for label in labels.values()}
        linked = link_event_keys(labels, keys, {"third"})
        self.assertEqual([linked[key] for key in ("S001", "S002", "S003")], ["third"] * 3)
        self.assertEqual(linked["S004"], "unrelated")

    def test_final_validation_checks_section_sources_and_angles(self):
        event = "alexandria ocasio cortez|announces candidacy|2028 senate"
        deep, government = SECTIONS[-1], SECTIONS[1]
        url = "https://example.org/senate"
        register = {event: {"section": deep, "sources": [url], "angles": ["Announcement", "Platform"]}}
        approved = {"event": event, "angle": 1}
        used = set()
        verify_registered_story(deep, [url], approved, register, used, set())
        with self.assertRaisesRegex(ValueError, "repeats a registered"):
            verify_registered_story(deep, [url], approved, register, used, set())
        with self.assertRaisesRegex(ValueError, "outside its assignment"):
            verify_registered_story(government, [url], approved, register, set(), set())
        with self.assertRaisesRegex(ValueError, "outside its assignment"):
            verify_registered_story(deep, ["https://example.org/other"], approved, register, set(), set())
        verify_registered_story(deep, [url], {**approved, "angle": 2}, register, used, set())


if __name__ == "__main__":
    unittest.main()
