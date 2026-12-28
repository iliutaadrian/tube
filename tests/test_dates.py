"""Upload dates: exact from the channel feed or from yt-dlp, else YouTube's own rounded age ("3 weeks ago")."""
import contextlib
import io
import os
import sys
import tempfile
import unittest

from tube_case import DAY, TubeCase, tube

# Gives dates only when it is asked for them, like yt-dlp.
FAKE_YTDLP = """
import json, sys
dated = "--extractor-args youtubetab:approximate_date" in " ".join(sys.argv)
print(json.dumps({"channel_id": "UCbenchNotesbenchNotesAA", "channel": "Bench Notes", "entries": [
    {"id": "walkingFilm", "title": "Plywood clock", "duration": 754, "timestamp": 1765152000 if dated else None},
    {"id": "premiere001", "title": "Soon", "duration": 90}]}))
"""


class FromYtdlp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        script = os.path.join(folder.name, "fake_ytdlp.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(FAKE_YTDLP)
        self.cmd = [sys.executable, script]

    def test_a_channel_list_has_rounded_dates(self):
        entries = tube.ytdlp_list(self.cmd, "https://www.youtube.com/@benchnotes/videos")["entries"]
        self.assertEqual({e["vid"]: e["published"] for e in entries}, {"walkingFilm": 1765152000, "premiere001": None})

    def test_search_results_have_rounded_dates(self):
        found = tube.ytdlp_search(self.cmd, "plywood clock", 20)
        self.assertEqual({e["vid"]: e["published"] for e in found}, {"walkingFilm": 1765152000, "premiere001": None})


class SearchResults(TubeCase):
    def setUp(self):
        super().setUp()
        self.youtube_finds("walkingFilm")

    def search(self, **changed):
        """YouTube finds the video again, with other words about it."""
        self.results = [{**self.results[0], **changed}]
        return self.app.search({"q": "lighthouse"})["youtube"][0]

    def test_a_card_has_the_date(self):
        self.assertEqual(self.search()["published"], self.now - 21 * DAY)

    def test_the_first_date_stays(self):
        self.search()
        self.assertEqual(self.search(published=self.now - 31 * DAY)["published"], self.now - 21 * DAY)

    def test_a_missing_date_is_filled(self):
        self.search(published=None)
        self.assertEqual(self.search(published=self.now - 31 * DAY)["published"], self.now - 31 * DAY)

    def test_a_missing_channel_is_filled_and_then_stays(self):
        self.assertIsNone(self.search(channel=None, channel_id=None)["channel"])
        self.search(channel="Sea Stories", channel_id="UCseaSeaSeaSeaSeaSeaSeaA")
        again = self.search(channel="Someone else", channel_id="UCelseElseElseElseElseAA")
        self.assertEqual(again["channel"], "Sea Stories")
        with self.app.connect() as con:
            stored = con.execute("SELECT channel_id FROM found_videos").fetchone()["channel_id"]
        self.assertEqual(stored, "UCseaSeaSeaSeaSeaSeaSeaA")


class ChannelVideos(TubeCase):
    """The channel's feed has only its newest uploads, and none at all when it is down."""

    def page(self, **query):
        return [v["vid"] for v in self.app.subs(query)["videos"]]

    def refresh(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertIsNone(self.app.refresh_channel(self.listed["id"]))

    def upload(self, vid):
        """A new upload, listed first. The feed does not have it."""
        self.listed["entries"].insert(0, {"vid": vid, "title": "Fresh from the bench", "duration": 754,
                                          "published": self.now - 7200})

    def says(self, vid, **more):
        """What yt-dlp answers about one video."""
        self.about[vid] = {"description": "Plans", "upload_date": "20251228", **more}

    def dates(self):
        with self.app.connect() as con:
            return {r["vid"]: (r["published"], r["sort_key"], r["date_approx"]) for r in con.execute(
                "SELECT * FROM sub_videos")}

    def test_a_video_outside_the_feed_shows_its_rounded_date(self):
        vid, = self.follow("Bench Notes", 21, in_feed=0)
        self.assertEqual(self.card(vid)["published"], self.now - 21 * DAY)

    def test_a_rounded_date_is_only_on_the_page_of_the_channel(self):
        vid, = self.follow("Bench Notes", 2, in_feed=0)
        self.assertEqual((self.shelf("subs"), self.page(), self.page(channel=self.listed["id"])), ([], [], [vid]))

    def test_the_first_rounded_date_stays(self):
        vid, = self.follow("Bench Notes", 21, in_feed=0)
        self.says(vid)
        self.listed["entries"][0]["published"] = self.now - 31 * DAY
        self.refresh()
        self.assertEqual(self.card(vid)["published"], self.now - 21 * DAY)

    def test_a_missing_date_is_filled_at_the_next_refresh(self):
        self.follow("Bench Notes")
        self.upload("freshUpload")
        self.says("freshUpload")
        self.listed["entries"][0]["published"] = None
        self.refresh()
        self.assertIsNone(self.card("freshUpload")["published"])
        self.listed["entries"][0]["published"] = self.now - 7200
        self.refresh()
        self.assertEqual(self.card("freshUpload")["published"], self.now - 7200)

    def test_the_feed_replaces_a_rounded_date(self):
        vid, = self.follow("Bench Notes", 2, in_feed=0)
        exact = self.now - 2 * DAY - 4321
        self.feed = {vid: (exact, 900, "Plans")}
        self.refresh()
        self.assertEqual((self.dates()[vid], self.shelf("subs")), ((exact, exact, 0), [vid]))

    def test_a_new_upload_is_on_home_while_the_feed_is_down(self):
        self.follow("Bench Notes", 3.2, 4.2, 5.2)
        self.feed = {}
        self.upload("freshUpload")
        self.says("freshUpload", timestamp=self.now - 5400)
        for _ in range(2):
            self.refresh()
        self.assertEqual(self.dates()["freshUpload"], (self.now - 5400, self.now - 5400, 0))
        self.assertEqual((self.shelf("subs")[0], self.asked), ("freshUpload", ["freshUpload"]))

    def test_yt_dlp_does_not_replace_the_time_of_the_feed(self):
        self.follow("Bench Notes", 3.2)
        self.upload("freshUpload")
        self.feed = {"freshUpload": (self.now - 5400, 900, "")}  # no text, so yt-dlp is asked for it
        self.says("freshUpload", timestamp=self.now - 9000)
        self.refresh()
        self.assertEqual((self.asked, self.dates()["freshUpload"]),
                         (["freshUpload"], (self.now - 5400, self.now - 5400, 0)))

    def test_the_exact_time_is_asked_for_when_the_description_is_there(self):
        self.follow("Bench Notes", 3.2)
        self.upload("freshUpload")
        self.refresh()  # yt-dlp has no answer yet
        self.says("freshUpload", timestamp=self.now - 5400, view_count=7515)
        opened = self.app.description("freshUpload")
        self.refresh()
        self.assertEqual(self.card("freshUpload")["published"], self.now - 5400)
        self.assertEqual(self.app.description("freshUpload"), opened)
        self.assertEqual(opened["views"], 7515)

    def test_opening_an_older_video_leaves_its_date(self):
        vids = self.follow("Bench Notes", 21, 28, 35, in_feed=0)
        before = self.dates()
        self.says(vids[1], timestamp=self.now - 29 * DAY)
        self.assertEqual(self.app.description(vids[1])["text"], "Plans")
        self.assertEqual(self.dates(), before)

    def test_a_channel_keeps_its_order_when_an_exact_time_is_far_from_the_estimate(self):
        # Most uploads of this channel are Shorts, so its feed has only two videos.
        vids = self.follow("Bench Notes", 6, 12, 49, 56, 63, 70, in_feed=2)
        self.says(vids[2], timestamp=self.now - 49 * DAY)
        self.refresh()
        self.assertEqual(self.dates()[vids[2]], (self.now - 49 * DAY, self.now - 49 * DAY, 0))
        self.assertEqual(self.page(channel=self.listed["id"]), vids)

    def test_a_channel_added_while_its_feed_is_down_keeps_its_order_when_the_feed_returns(self):
        weekly = range(7, 7 * 41, 7)
        vids = self.follow("Bench Notes", *weekly, in_feed=0)
        self.listed["entries"] = self.listed["entries"][:tube.REFRESH_WINDOW]
        self.feed_has(vids[:15], weekly)
        self.refresh()
        self.assertEqual(self.page(channel=self.listed["id"]), vids)
        self.assertEqual(self.page(), vids[:15])
        self.assertEqual(self.dates()[vids[14]], (self.now - 105 * DAY, self.now - 105 * DAY, 0))
        self.assertEqual(self.asked, [])

    def test_the_same_when_yt_dlp_told_the_newest_times_before_the_feed_returned(self):
        weekly = range(7, 7 * 41, 7)
        vids = self.follow("Bench Notes", *weekly, in_feed=0)
        self.listed["entries"] = self.listed["entries"][:tube.REFRESH_WINDOW]
        for vid, age in zip(vids[:3], weekly):
            self.says(vid, timestamp=self.now - age * DAY)
        self.refresh()
        self.assertEqual((self.page(channel=self.listed["id"]), self.page()), (vids, vids[:3]))
        self.feed_has(vids[:15], weekly)
        self.refresh()
        self.assertEqual((self.page(channel=self.listed["id"]), self.page()), (vids, vids[:15]))
        self.assertEqual(self.asked, vids[:3])

    def test_an_exact_time_moves_nothing_but_older_estimates_of_its_channel(self):
        self.follow("Sea Stories", *range(1, 21), in_feed=0)
        self.follow("Bench Notes", 3.2, 4.2)
        before = self.dates()
        self.upload("freshUpload")  # listed days after it came, the server was off
        self.upload("premiere001")
        self.says("freshUpload", timestamp=self.now - 3 * DAY)
        self.refresh()
        after = self.dates()
        self.assertEqual(after.pop("premiere001"), (self.now - 7200, self.now - DAY, 1))
        self.assertEqual(after.pop("freshUpload"), (self.now - 3 * DAY, self.now - 3 * DAY, 0))
        self.assertEqual(after, before)

    def test_an_exact_time_newer_than_the_estimate_moves_nothing(self):
        self.follow("Bench Notes", 3.2, 4.2, 5.2, in_feed=1)
        before = self.dates()
        self.upload("freshUpload")
        self.says("freshUpload", timestamp=self.now - 5400)
        self.refresh()
        after = self.dates()
        self.assertEqual(after.pop("freshUpload"), (self.now - 5400, self.now - 5400, 0))
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
