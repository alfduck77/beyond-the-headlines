import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from editorial import (
    History, consolidate_rundown, section_minimum, cross_desk_repeat, record_story_failure, check_paragraphs, check_review, episode_assignments, episode_word_bounds, load_history, paragraph_digest,
    numbered_passages, verified_passage_ids, paragraphs_from_markdown, plan_sources, section_rundown, possible_follow_ups, repeated_review_topic, primary_story_cluster, tokens,
)
from numeric_evidence import normalized_numbers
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


MORE_DETAIL = [
    "The refuge will open on evenings when the regional weather service issues a flood warning. Council workers have arranged space for wet clothing and a separate room for people who need to make phone calls. Residents can bring small pets in carriers. The building has an accessible entrance and backup batteries for the reception desk. A local volunteer group will help run the sign-in desk.",
    "The dispute concerns the method used to score competing bids for repairs to a municipal bridge. The ruling leaves the contract in place while the judge hears further evidence. Attorneys for the bidders disagree over whether the city followed the original scoring rules. The judge has asked for a full copy of the procurement record. Oral arguments have yet to be scheduled.",
    "The clinic will share a waiting room with the hospital's imaging service. Appointments will be staggered to limit congestion during the afternoon. The site has a dedicated lift and a covered drop-off area for patients arriving by shuttle. Staff plan to keep a small equipment lending service at the front desk. Patients who need assistance with a referral can call the hospital scheduling office.",
    "The expedition covered a series of channels created by sediment moving away from the coast. Mapping crews took turns operating the sonar equipment over long transects. The team will compare the results against lower-resolution maps made several years ago. A public archive will receive the final maps after the survey crew finishes its quality checks. Those files will include notes on navigation and sea conditions.",
    "The prototype carries passenger weight in the form of containers filled with water. Engineers can move the containers around the cabin to reproduce uneven loading. The crossing takes place on a closed circuit near the maintenance yard. Crews also plan to measure how quickly the batteries recover between trips. Officials will review the operating costs and maintenance reports before deciding whether to build a second vessel.",
]


class EditorialTests(unittest.TestCase):
    def test_numbered_passages_must_come_from_the_paragraph_citations(self):
        article = {"id": "S001", "title": "Patients monitored", "body": "A measured outcome."}
        evidence = {"S001": numbered_passages(article),
                    "S002": numbered_passages({**article, "id": "S002"})}
        self.assertEqual(evidence["S001"]["S001:3"], "A measured outcome.")
        self.assertEqual(verified_passage_ids(["S001:3"], ["S001"], evidence), ["S001:3"])
        for ids in ([], ["S001:2"], ["S002:3"], ["S001:99"], [1]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                verified_passage_ids(ids, ["S001"], evidence)

    def test_story_retry_distinguishes_repeat_from_unverified_citation(self):
        failures, blocked = {}, set()
        record_story_failure(1, failures, blocked, repeat=True)
        record_story_failure(2, failures, blocked)
        self.assertEqual(blocked, {1})
        record_story_failure(2, failures, blocked)
        self.assertEqual(blocked, {1, 2})

    def test_december_8_government_exhausted_while_episode_length_is_feasible(self):
        later = [500, 500, 750]
        self.assertLessEqual(section_minimum(500, 503, later, True), 402)
        self.assertGreater(section_minimum(500, 503, later, False), 402)
        self.assertEqual(section_minimum(750, 1830, [], False), 670)
        self.assertEqual(section_minimum(750, 1780, [], False), 720)
        self.assertEqual(section_minimum(750, 1980, [], False), 520)
        self.assertGreater(section_minimum(500, 300, later, True), 402)

    def test_december_8_different_angles_on_same_event(self):
        examples = json.loads((FIXTURES / "dec8-cross-desk.json").read_text())
        world, government, science, deep = examples
        self.assertEqual(cross_desk_repeat(government, "Government", [("World", world)]), "World")
        self.assertEqual(cross_desk_repeat(deep, "Deep Dive", [("Science", science)]), "Science")
        self.assertFalse(cross_desk_repeat(science, "Science", [("World", world)]))
        self.assertFalse(cross_desk_repeat(deep, "Deep Dive", [("Deep Dive", science)]))

    def test_replay_december_5_to_7(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            shutil.copytree(FIXTURES, directory / "episodes")
            results = {}
            for path in sorted(FIXTURES.glob("2026-12-*.md")):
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

    def test_live_rehearsal_catches_old_arch_story_under_new_link(self):
        rehearsal = FIXTURES / "rehearsal-government.md"
        paragraphs = [{"text": body, "sources": ["S001"]} for _, body, _ in
                      paragraphs_from_markdown(rehearsal.read_text())]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            shutil.copytree(FIXTURES, directory / "episodes",
                            ignore=shutil.ignore_patterns("rehearsal-government.md"))
            history = load_history("2026-12-08", directory)
        matches = possible_follow_ups(paragraphs, history)
        self.assertEqual({i: match["date"] for i, match in matches.items()},
                         {1: "2026-12-07", 2: "2026-12-07"})
        review = {"verdicts": [
            {"paragraph": 1, "status": "new_development", "topic": "Charges upgraded",
             "previous_date": "2026-12-07"},
            {"paragraph": 2, "status": "new_story", "topic": "TikTok settlement arch funding"},
        ]}
        source = {"url": "https://npr.org/rehearsal", "published": "2026-12-08"}
        with self.assertRaisesRegex(ValueError, "Paragraph 2 overlaps coverage from 2026-12-07"):
            check_review(review, paragraphs, {"S001": source}, SECTIONS[1],
                         {"2026-12-07"}, matches)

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

    def test_rundown_protects_both_deep_dive_topics_and_assigns_regular_stories(self):
        world, government, _, science, deep = SECTIONS

        def article(i, category, title, host, **extra):
            return {"id": i, "title": title, "url": f"https://{host}/{i}",
                    "category": category, **extra}

        articles = [
            article("S001", science, "Carina Nebula Complex from Roman Space Telescope", "nasa.gov"),
            article("S002", world, "Pentagon prepares to pull troops from Europe", "npr.org"),
            article("S003", deep, "NASA Releases First Images From Nancy Grace Roman Space Telescope",
                    "nasa.gov", deep_topic=0),
            article("S004", deep, "See the first images from NASA’s Roman space telescope",
                    "sciencenews.org", deep_topic=0),
            article("S005", deep, "Pentagon prepares to pull troops from Europe", "npr.org", deep_topic=1),
            article("S006", deep, "Ukraine aid at risk this Friday", "aljazeera.com", deep_topic=1),
            article("S007", science, "New maps of tidal flooding", "bbc.com"),
            article("S008", science, "Dark matter in nearby galaxies", "sciencenews.org"),
            article("S009", government, "Court sets an election deadline", "npr.org"),
            article("S010", world, "Court sets an election deadline", "bbc.com"),
        ]
        plan = plan_sources(articles, History())
        self.assertEqual([row["sources"] for row in section_rundown(plan[deep])],
                         [["S003", "S004"], ["S005", "S006"]])
        self.assertEqual([a["id"] for a in plan[science]], ["S007", "S008"])
        assignments = section_rundown(plan[science], primary_count=1)
        self.assertEqual([(row["sources"], row["alternate"]) for row in assignments],
                         [(["S007"], False), (["S008"], True)])
        shared = [row["sources"] for section in (world, government)
                  for row in section_rundown(plan[section])]
        self.assertEqual(len(shared), 1)
        self.assertEqual(set(shared[0]), {"S009", "S010"})

    def test_gemini_rundown_reorders_choices_and_rejects_duplicate_assignments(self):
        articles = [
            {"id": f"S{i:03}", "title": title, "category": section,
             "url": f"https://{host}/news/{i}", **extra}
            for i, (title, section, host, extra) in enumerate([
                ("Coastal floods close roads", SECTIONS[0], "bbc.com", {}),
                ("Court sets new hearing", SECTIONS[1], "npr.org", {}),
                ("Hospital opens outpatient clinic", SECTIONS[2], "statnews.com", {}),
                ("Expedition maps canyon", SECTIONS[3], "nasa.gov", {}),
                ("Electric ferry trials begin", SECTIONS[4], "bbc.com", {"deep_topic": 0}),
                ("Battery ferry begins testing", SECTIONS[4], "npr.org", {"deep_topic": 0}),
                ("Airline uses low-carbon fuel", SECTIONS[4], "bbc.com", {"deep_topic": 1}),
                ("New alternative fuel trial", SECTIONS[4], "npr.org", {"deep_topic": 1}),
            ])
        ]
        candidates = plan_sources(articles, History())
        votes = [{"lead": f"S{i:03}", "section": section} for i, section in enumerate(SECTIONS[:4])]
        votes += [{"lead": lead, "section": SECTIONS[-1]} for lead in ("S006", "S004")]
        _, rundown = episode_assignments(candidates, votes)
        self.assertEqual([s["deep_topic"] for s in rundown[SECTIONS[-1]]], [1, 0])
        with self.assertRaisesRegex(ValueError, "repeated story"):
            episode_assignments(candidates, votes + votes[:1])

    def test_rejects_repeat_hidden_in_a_different_story(self):
        failures = json.loads((FIXTURES / "dec8-review-misses.json").read_text())
        paragraph = {"text": failures["mixed_story"], "sources": ["S028"]}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            shutil.copytree(FIXTURES, directory / "episodes")
            history = load_history("2026-12-08", directory)
        matches = possible_follow_ups([paragraph], history)
        self.assertEqual(matches[1]["date"], "2026-12-07")
        self.assertTrue(matches[1]["embedded"])
        verdict = {"paragraph": 1, "status": "new_development", "topic": "Arizona citizenship law",
                   "previous_date": "2026-12-07"}
        with self.assertRaisesRegex(ValueError, "embeds a repeated story"):
            check_review({"verdicts": [verdict]}, [paragraph],
                         {"S028": {"published": "2026-12-08", "url": "https://npr.org/s028"}},
                         SECTIONS[1], {"2026-12-07"}, matches)
        clean = paragraph["text"].split(" Meanwhile,")[0]
        self.assertEqual(possible_follow_ups([{"text": clean}], history), {})

    def test_syria_anniversary_and_returnees_share_one_story(self):
        world = SECTIONS[0]
        articles = [
            {"id": "S002", "title": "Syrians celebrate two years since ouster of Assad dynasty",
             "published": "2026-12-08T19:08:48+00:00",
             "body": "More than three million internally displaced people and others have returned."},
            {"id": "S006", "title": "Nearly 4 million Syrians return home two years after political transition",
             "published": "2026-12-08T12:00:00+00:00",
             "summary": "Refugees and internally displaced Syrians have returned home."},
            {"id": "S012", "title": "Syrians return home one year after another transition",
             "published": "2026-12-08T12:00:00+00:00",
             "body": "Internally displaced people have returned."},
        ]
        stories = [{"story": a["title"], "sources": [a["id"]], "alternate": False} for a in articles]
        self.assertEqual([s["sources"] for s in consolidate_rundown({world: articles}, {world: stories})[world]],
                         [["S002", "S006"], ["S012"]])
        self.assertEqual(stories[0]["sources"], ["S002"])

    def test_deep_dive_rejects_repeated_topic_with_same_evidence(self):
        failures = json.loads((FIXTURES / "dec8-review-misses.json").read_text())
        first, repeated = failures["deep_dive_reviews"]
        self.assertTrue(repeated_review_topic(repeated, [first]))
        self.assertFalse(repeated_review_topic({**repeated, "topic": "Senate campaign financing"}, [first]))

    def test_written_numbers_match_digits_without_losing_the_unit(self):
        for written, digits in [
            ("forty percent", "40%"), ("one hundred and twenty-five percent", "125%"),
            ("one thousand two hundred people", "1,200 people"),
            ("three hundred million dollars", "$300 million"),
        ]:
            with self.subTest(written=written):
                self.assertEqual(normalized_numbers(written), normalized_numbers(digits, source=True))
        self.assertTrue(normalized_numbers("forty percentage points") - normalized_numbers("40%", source=True))
        self.assertTrue(normalized_numbers("forty-one percent") - normalized_numbers("40%", source=True))

    def test_primary_story_can_cite_related_reporting_from_a_second_cluster(self):
        sources = {
            "S031": {"story_cluster": 1},  # The telescope's initial images
            "S035": {"story_cluster": 2},  # A detailed account of one of those images
            "S039": {"story_cluster": 3},  # A separate instrument milestone
        }
        self.assertEqual(primary_story_cluster(["S031", "S035"], sources, set()), 1)
        self.assertEqual(primary_story_cluster(["S039"], sources, {1}), 3)
        with self.assertRaisesRegex(ValueError, "repeats a story cluster"):
            primary_story_cluster(["S031"], sources, {1})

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

    def test_audio_and_script_share_reviewed_and_legacy_word_limits(self):
        self.assertEqual(episode_word_bounds({"date": "2026-12-07", "editorial_topics": [{}]}), (2500, 3000))
        self.assertEqual(episode_word_bounds({"date": "2026-12-07"}), (2500, 3000))
        self.assertEqual(episode_word_bounds({"date": "2026-12-07", "short_edition": True}), (2500, 3000))
        self.assertEqual(episode_word_bounds({
            "date": "2026-12-07", "short_edition": True, "editorial_topics": [{}],
        }), (500, 3000))
        self.assertEqual(episode_word_bounds({"date": "2026-12-01", "technical_test": True}), (60, 250))

    def test_pre_audio_validator_accepts_reviewed_short_edition_and_binds_review_to_text(self):
        clean = [f"{summary} {detail}" for summary, detail in zip(CLEAN_PARAGRAPHS, MORE_DETAIL)]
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
                    for s, p, u in zip(SECTIONS, clean, urls)],
                "failure_log": [],
            }

        with tempfile.TemporaryDirectory() as tmp:
            def validate(value):
                (Path(tmp) / "briefing.json").write_text(json.dumps(value))
                return subprocess.run([sys.executable, str(ROOT / "validate.py")],
                                      cwd=tmp, capture_output=True, text=True)

            short = validate(job(clean))
            self.assertIn("outside 2500 to 3000", short.stderr)
            shortened = {**job(clean), "short_edition": True}
            accepted_short = validate(shortened)
            self.assertEqual(accepted_short.returncode, 0, accepted_short.stderr)
            shortened["editorial_topics"] = shortened["editorial_topics"][:-1]
            self.assertIn("Missing editorial review", validate(shortened).stderr)
            clean[:] = [" ".join((p.split() * 16)[:520]) for p in clean]
            accepted = validate(job(clean))
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            duplicate = validate(job([clean[0], *clean[:-1]]))
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertIn("Editorial duplication", duplicate.stderr)
            altered = validate(job([clean[0].replace("shelter", "library"), *clean[1:]]))
            self.assertNotEqual(altered.returncode, 0)
            self.assertIn("Editorial review does not match", altered.stderr)
