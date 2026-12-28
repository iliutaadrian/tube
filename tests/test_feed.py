"""A new upload's description is stored before anyone opens it, from the channel feed or from yt-dlp."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
import tube

CHANNEL = {"id": "UCX6OQ3DkcsbYNE6H8uQQuVA", "name": "Bench Notes"}
PUBLISHED = 1766878212  # 2025-12-27 23:30:12 UTC

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
 <entry><yt:videoId>withText001</yt:videoId><published>2025-12-27T23:30:12+00:00</published><media:group>
  <media:description>Șase ore de lucru.
Plans: https://example.com/a?b=1&amp;c=2</media:description>
  <media:community><media:statistics views="31765"/></media:community></media:group></entry>
 <entry><yt:videoId>emptyText02</yt:videoId><published>2025-12-26T08:30:00+00:00</published><media:group>
  <media:description/></media:group></entry>
 <entry><yt:videoId>noDate00003</yt:videoId></entry>
</feed>"""


class Feed(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.listed, self.feed, self.asked = [], {}, []
        self.app = tube.App({"data_dir": self.dir.name}, rss=lambda channel_id: self.feed, describe=self.describe,
                            list_channel=lambda url, limit: {**CHANNEL, "entries": self.listed})

    def describe(self, vid):
        self.asked.append(vid)
        return {"description": "from yt-dlp", "upload_date": "20240229", "timestamp": 1709200800, "view_count": 7}

    def upload(self, vid):
        self.listed.append({"vid": vid, "title": "Dovetail jig, part " + vid, "duration": 754, "published": 1766880000})

    def stored(self):
        with self.app.connect() as con:
            return {r["vid"]: r["text"] for r in con.execute("SELECT vid, text FROM descriptions")}

    def test_reads_date_views_and_text_from_the_feed(self):
        with mock.patch.object(tube.urllib.request, "urlopen", return_value=io.BytesIO(FEED.encode())):
            self.assertEqual(tube.fetch_rss(CHANNEL["id"]), {
                "withText001": (PUBLISHED, 31765, "Șase ore de lucru.\nPlans: https://example.com/a?b=1&c=2"),
                "emptyText02": (1766737800, None, "")})

    def test_new_uploads_open_without_asking_youtube(self):
        for n in range(30):
            self.upload(f"upload{n:05}")
        self.feed = {f"upload{n:05}": (PUBLISHED - n * 3600, 31765 + n, f"Part {n}") for n in range(15)}
        self.app.subscribe(CHANNEL["id"])
        self.assertEqual(self.app.description("upload00014"),
                         {"text": "Part 14", "upload_date": "20251227", "views": 31779})
        self.assertEqual(self.app.description("upload00000")["text"], "Part 0")
        self.assertEqual((len(self.stored()), self.asked), (15, []))

    def test_an_edited_description_replaces_the_stored_one(self):
        self.upload("withText001")
        self.feed = {"withText001": (PUBLISHED, 12, "Links soon")}
        self.app.subscribe(CHANNEL["id"])
        self.feed = {"withText001": (PUBLISHED, 31765, "Links: https://example.com")}
        self.assertIsNone(self.app.refresh_channel(CHANNEL["id"]))
        self.assertEqual(self.app.description("withText001"),
                         {"text": "Links: https://example.com", "upload_date": "20251227", "views": 31765})
        self.assertEqual(self.asked, [])

    def test_an_empty_feed_text_is_left_to_yt_dlp_and_erases_nothing(self):
        for vid in ("withText001", "emptyText02"):
            self.upload(vid)
        self.feed = {"withText001": (PUBLISHED, 12, "Plans in the link"), "emptyText02": (PUBLISHED, 12, "")}
        self.app.subscribe(CHANNEL["id"])
        self.feed = {"withText001": (PUBLISHED, 13, "")}
        self.assertIsNone(self.app.refresh_channel(CHANNEL["id"]))
        self.assertEqual(self.app.description("withText001")["text"], "Plans in the link")
        self.assertEqual(self.app.description("emptyText02")["text"], "from yt-dlp")

    def test_the_newest_uploads_are_described_ahead_when_the_feed_is_down(self):
        self.app.subscribe(CHANNEL["id"])
        for n in range(5):
            self.upload(f"upload{n:05}")
        self.app.rss = mock.Mock(side_effect=OSError("HTTP Error 503: Service Unavailable"))
        for _ in range(2):
            with contextlib.redirect_stderr(io.StringIO()) as log:
                self.assertIsNone(self.app.refresh_channel(CHANNEL["id"]))
            self.assertEqual(log.getvalue(), f"feed {CHANNEL['id']} failed: HTTP Error 503: Service Unavailable\n")
        self.assertEqual(self.app.description("upload00002"),
                         {"text": "from yt-dlp", "upload_date": "20240229", "views": None})
        self.assertEqual(self.asked, ["upload00000", "upload00001", "upload00002"])

    def test_a_description_that_fails_ahead_is_asked_again_and_is_no_channel_error(self):
        def describe(vid):
            if vid == "premiere001":
                raise RuntimeError("Premieres in 3 hours")
            return self.describe(vid)
        self.app.subscribe(CHANNEL["id"])
        for vid in ("premiere001", "withText001"):
            self.upload(vid)
        self.app.describe = describe
        with contextlib.redirect_stderr(io.StringIO()) as log:
            self.assertIsNone(self.app.refresh_channel(CHANNEL["id"]))
        self.assertIn("video premiere001: Could not read the description: Premieres in 3 hours", log.getvalue())
        self.assertEqual(self.stored(), {"withText001": "from yt-dlp"})
        self.app.describe = self.describe
        self.assertIsNone(self.app.refresh_channel(CHANNEL["id"]))
        self.assertEqual(self.stored(), {"withText001": "from yt-dlp", "premiere001": "from yt-dlp"})

    def test_an_older_video_is_fetched_once(self):
        self.upload("olderVideo1")
        self.app.subscribe(CHANNEL["id"])
        for _ in range(2):
            self.assertEqual(self.app.description("olderVideo1"),
                             {"text": "from yt-dlp", "upload_date": "20240229", "views": 7})
        self.assertEqual(self.asked, ["olderVideo1"])

    def test_views_that_are_no_whole_number_are_unknown(self):
        self.upload("olderVideo1")
        self.app.subscribe(CHANNEL["id"])
        self.app.describe = lambda vid: {**self.describe(vid), "view_count": "31,765"}
        self.assertEqual(self.app.description("olderVideo1"),
                         {"text": "from yt-dlp", "upload_date": "20240229", "views": None})

    def test_a_short_in_the_feed_is_not_kept(self):
        self.upload("withText001")
        self.feed = {"withText001": (PUBLISHED, 12, "Long video"), "aShortClip1": (PUBLISHED, 900, "#shorts")}
        self.app.subscribe(CHANNEL["id"])
        self.assertEqual(self.stored(), {"withText001": "Long video"})
        with self.assertRaisesRegex(tube.HttpError, "Unknown video"):
            self.app.description("aShortClip1")


if __name__ == "__main__":
    unittest.main()
