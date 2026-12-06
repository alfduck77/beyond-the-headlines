import unittest
from publication_health import feed_entry, BASE

DAY = "2026-12-06"
ITEM = f'<item><guid>beyond-the-headlines-{DAY}</guid><enclosure url="{BASE}/episodes/{DAY}.mp3" length="123456" type="audio/mpeg"/><itunes:duration>1234</itunes:duration></item>'
def rss(items=""):
    return f'<rss xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>{items}</channel></rss>'
class Health(unittest.TestCase):
    def test_present(self):
        self.assertEqual(feed_entry(rss(ITEM), DAY), (f"{BASE}/episodes/{DAY}.mp3",123456))
    def test_missing(self):
        self.assertIsNone(feed_entry(rss(), DAY))
    def test_duplicate(self):
        with self.assertRaises(ValueError): feed_entry(rss(ITEM+ITEM),DAY)
    def test_wrong_url(self):
        with self.assertRaises(ValueError): feed_entry(rss(ITEM.replace(BASE,"https://example.com")),DAY)
    def test_short_duration(self):
        with self.assertRaises(ValueError): feed_entry(rss(ITEM.replace(">1234<",">3<")),DAY)
    def test_bad_feed(self):
        with self.assertRaises(ValueError): feed_entry("<html/>",DAY)
    def test_wrong_size(self):
        with self.assertRaises(ValueError): feed_entry(rss(ITEM.replace('length="123456"','length="4"')),DAY)
if __name__ == "__main__": unittest.main()
