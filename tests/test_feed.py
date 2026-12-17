import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import feed

SITEMAP = """<urlset>
<url><loc>https://www.anthropic.com/news/old-post</loc><lastmod>2026-10-09</lastmod></url>
<url><loc>https://www.anthropic.com/news/new-post</loc></url>
<url><loc>https://www.anthropic.com/news/</loc></url>
<url><loc>https://www.anthropic.com/legal/other</loc></url>
</urlset>"""

WIDER = """<urlset>
<url><loc>https://www.anthropic.com/news/old-post</loc></url>
<url><loc>https://www.anthropic.com/research/a-paper</loc></url>
<url><loc>https://www.anthropic.com/research/team/interpretability</loc></url>
<url><loc>https://www.anthropic.com/features/a-story</loc></url>
<url><loc>https://www.anthropic.com/claude-next</loc></url>
<url><loc>https://www.anthropic.com/careers/a-job</loc></url>
<url><loc>https://www.anthropic.com/</loc></url>
<url><loc>https://claude.com/pricing</loc></url>
</urlset>"""
R = "https://www.anthropic.com/research/"


def page(title, published, desc="d &amp; e"):
    return (f'<html><head><meta property="og:title" content="{title}"/>'
            f'<meta property="og:description" content="{desc}"/>'
            f'<meta property="article:published_time" content="{published}"/></head></html>')


PAGES = {"https://www.anthropic.com/news/old-post": page("Old", "2026-06-11T13:00:00.000Z"),
         "https://www.anthropic.com/news/new-post": page("New &amp; shiny", "2026-10-12T17:00:00.000Z")}


class FeedTests(unittest.TestCase):
    def setUp(self):
        feed.PAUSE_S = 0

    def test_posts_outside_the_listed_sections_are_left_out(self):
        self.assertEqual(feed.post_urls(SITEMAP), sorted(PAGES))

    def test_section_posts_and_top_level_pages_are_listed(self):
        site = "https://www.anthropic.com/"
        self.assertEqual(feed.post_urls(WIDER), [site + "claude-next", site + "features/a-story",
                                                 site + "news/old-post", R + "a-paper"])

    def test_alignment_links_drop_index_html(self):
        home = '<a href="2024/safety-cases/index.html">a</a><a href="2026/taste/">b</a><a href="/reports/">c</a>'
        self.assertEqual(feed.alignment_urls(home), [feed.ALIGNMENT + "2024/safety-cases/",
                                                     feed.ALIGNMENT + "2026/taste/"])

    def test_a_source_read_for_the_first_time_posts_nothing_old(self):
        seen = {"https://www.anthropic.com/news/old-post": {"published": "2026-06-11T13:00:00Z", "title": "Old"}}
        urls = feed.post_urls(WIDER) + [feed.ALIGNMENT + "2026/taste/"]
        calls = []
        self.assertEqual(feed.backfill(seen, urls, 0), 4)
        self.assertEqual(feed.update(seen, urls, lambda u: calls.append(u), 0), 0)
        self.assertEqual(calls, [])
        root = ET.fromstring(feed.render(seen, 0))
        self.assertEqual([i.find("link").text for i in root.iter("item")],
                         ["https://www.anthropic.com/news/old-post"])

    def test_a_later_post_from_a_backfilled_source_is_new(self):
        seen = {}
        feed.backfill(seen, [R + "a-paper"], 0)
        later = [R + "a-paper", R + "b-paper"]
        self.assertEqual(feed.backfill(seen, later, 5), 0)
        feed.update(seen, later, {R + "b-paper": page("B", "2026-12-17T17:00:00.000Z")}.__getitem__, 5)
        root = ET.fromstring(feed.render(seen, 5))
        self.assertEqual([t.text for t in root.iter("title")][1:], ["B"])

    def test_items_order_by_publish_time_not_lastmod(self):
        seen = {}
        feed.update(seen, feed.post_urls(SITEMAP), PAGES.__getitem__, 0)
        root = ET.fromstring(feed.render(seen, 0))
        titles = [t.text for t in root.iter("title")][1:]
        self.assertEqual(titles, ["New & shiny", "Old"])
        self.assertIn("12 Oct 2026", root.find("channel/item/pubDate").text)

    def test_a_known_post_is_not_fetched_again(self):
        seen = {}
        feed.update(seen, feed.post_urls(SITEMAP), PAGES.__getitem__, 0)
        calls = []
        new = feed.update(seen, feed.post_urls(SITEMAP), lambda u: calls.append(u), 0)
        self.assertEqual((new, calls), (0, []))

    def test_unchanged_input_renders_the_same_feed(self):
        seen = {}
        feed.update(seen, feed.post_urls(SITEMAP), PAGES.__getitem__, 0)
        self.assertEqual(feed.render(seen, 0), feed.render(seen, 999999))

    def test_a_failed_fetch_is_retried_next_run(self):
        seen = {}

        def boom(url):
            raise OSError("down")

        feed.update(seen, feed.post_urls(SITEMAP), boom, 0)
        self.assertEqual(seen, {})

    def test_a_publish_time_without_a_zone_sorts_as_utc(self):
        seen = {"a": {"published": "2026-10-01T09:00:00"},
                "b": {"published": "2026-10-02T09:00:00.000Z"}}
        root = ET.fromstring(feed.render(seen, 0))
        self.assertEqual([i.find("link").text for i in root.iter("item")], ["b", "a"])


if __name__ == "__main__":
    unittest.main()
