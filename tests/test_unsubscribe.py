"""Removing a channel: what you played, saved or liked stays in its lists."""
import unittest

from tube_case import TubeCase, tube


class RemovedChannel(TubeCase):
    def setUp(self):
        super().setUp()
        self.played, self.saved, self.liked, self.hidden, self.untouched = self.follow(
            "Bench Notes", 1, 2, 3, 4, 5, in_feed=1)
        self.channel = self.listed["id"]
        self.play(self.played, 600)
        for vid, mark in ((self.saved, "later"), (self.liked, "liked"), (self.hidden, "hidden")):
            self.app.set_state({"vid": vid, mark: True})

    def kept(self):
        with self.app.connect() as con:
            return {r["vid"]: dict(r) for r in con.execute("SELECT * FROM found_videos")}

    def test_your_lists_keep_what_you_touched(self):
        self.app.unsubscribe(self.channel)
        self.assertEqual([self.list(kind) for kind in ("history", "unfinished", "later", "liked")],
                         [[self.played], [self.played], [self.saved], [self.liked]])

    def test_a_kept_card_changes_only_its_source(self):
        before = {vid: self.card(vid) for vid in (self.played, self.saved, self.hidden)}
        self.app.unsubscribe(self.channel)
        for vid, card in before.items():
            self.assertEqual(self.card(vid), {**card, "source": "yt", "channel_id": None})
        self.assertEqual(self.asked, [])

    def test_the_rest_goes(self):
        other, = self.follow("Sea Stories", 1)
        self.play(other, 600)
        self.app.unsubscribe(self.channel)
        self.assertEqual([c["name"] for c in self.app.channels()["channels"]], ["Sea Stories"])
        self.assertEqual(self.app.subs({"channel": self.channel})["videos"], [])
        self.assertEqual(set(self.kept()), {self.played, self.saved, self.liked, self.hidden})

    def test_a_search_result_without_a_channel_gets_its_name(self):
        self.youtube_finds(self.saved)
        self.results = [{**self.results[0], "channel": None, "channel_id": None}]
        self.app.search({"q": "lighthouse"})
        self.app.unsubscribe(self.channel)
        row = self.kept()[self.saved]
        self.assertEqual((row["channel"], row["channel_id"]), ("Bench Notes", self.channel))

    def test_an_unknown_channel(self):
        with self.assertRaisesRegex(tube.HttpError, "Unknown channel") as caught:
            self.app.unsubscribe("UCnobodyNobodyNobodyNobA")
        self.assertEqual(caught.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
