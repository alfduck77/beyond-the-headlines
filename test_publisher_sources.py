import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from research_pipeline import FEEDS, allowed_url, deep_candidates, diverse, extract, prefer_readable, publisher


def item(host, title, evidence, category="World Affairs & Geopolitics"):
    return {"url": f"https://{host}/news", "title": title, "age_hours": 2,
            "body": evidence, "publisher": host, "category": category}


class PublisherSources(unittest.TestCase):
    def test_subdomains_are_one_publisher(self):
        self.assertEqual(publisher(item("science.nasa.gov", "", "")), publisher(item("www.nasa.gov", "", "")))

    def test_all_feeds_allowed(self):
        for urls in FEEDS.values():
            for url in urls:
                self.assertTrue(allowed_url(url), url)

    def test_embedded_reporting_survives_unavailable_webpage(self):
        body = "publisher evidence " * 80
        with patch("research_pipeline.download", side_effect=AssertionError("unneeded fetch")):
            result = extract({"feed_text": body, "url": "https://kffhealthnews.org/news"})
        self.assertEqual(result["body"], body)
        self.assertEqual(result["extraction"], "publisher_feed_text")

    def test_selection_gives_multiple_publishers_a_place(self):
        rows = [item("one.org", "Forest restoration grant approved", ""),
                item("one.org", "Freshwater species survey begins", ""),
                item("two.org", "Court releases election decision", "")]
        self.assertEqual(diverse(rows, 2), [rows[0], rows[2]])

    def test_policy_can_lead_deep_dive_and_wire_copy_is_discarded(self):
        section = "Government, Law & Public Policy"
        first = item("stateline.org", "State supreme court rules on ballot access",
                     "Detailed courtroom reporting " * 40, section)
        second = item("scotusblog.com", "New ballot access rules in state supreme court",
                      "Independent legal analysis " * 40, section)
        copy = item("other.org", first["title"], first["body"], section)
        archive = {k: [] for k in FEEDS}
        archive[section] = [first, second, copy]
        with ThreadPoolExecutor(1) as pool:
            results = deep_candidates(archive, [], pool, {a["url"]: a for a in archive[section]})
        self.assertEqual(len(results), 2)
        self.assertTrue(all(a["category"] == "Today's Deep Dive" for a in results))
        self.assertEqual(len({a["body"] for a in results}), 2)

    def test_readable_articles_come_before_headline_only_items(self):
        thin = item("france.example", "Headline only", "")
        readable = item("npr.org", "Full report", "reporting " * 150)
        second = item("bbc.com", "Another full report", "detail " * 150)
        self.assertEqual(prefer_readable([thin, readable, second], 2), [readable, second])

    def test_headline_only_items_fill_remaining_places(self):
        thin = item("un.org", "Statement", "short summary")
        readable = item("npr.org", "Full report", "reporting " * 150)
        self.assertEqual(prefer_readable([thin, readable], 5), [readable, thin])

    def test_blocked_feeds_removed(self):
        urls = [u for urls in FEEDS.values() for u in urls]
        for blocked in ("theguardian.com", "fda.gov", "france24.com", "crisisgroup.org", "plos.org"):
            self.assertFalse(any(blocked in u for u in urls), blocked)
