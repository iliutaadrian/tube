"""The video page: also for a video that was in no list, which YouTube is asked about first."""
import unittest

from tube_case import DAY, TubeCase, tube


class NeverSeen(TubeCase):
    """A video opened by its address."""

    def setUp(self):
        super().setUp()
        self.uploaded = self.now - 21 * DAY - 4321
        self.about["walkingFilm"] = {
            "title": "Un far în furtună", "channel": "Sea Stories", "channel_id": "UCseaSeaSeaSeaSeaSeaSeaA",
            "duration": 1201, "description": "Map: https://example.com", "upload_date": "20251206",
            "timestamp": self.uploaded, "view_count": 462310}

    def refused(self, vid):
        with self.assertRaises(tube.HttpError) as caught:
            self.app.video(vid)
        return caught.exception.status, str(caught.exception)

    def test_it_opens_and_stays(self):
        for _ in range(2):
            opened = self.app.video("walkingFilm")
        self.assertEqual(opened["video"], {
            "vid": "walkingFilm", "source": "yt", "title": "Un far în furtună", "channel": "Sea Stories",
            "channel_id": None, "duration": 1201, "views": 462310, "published": self.uploaded, "liked": False,
            "later": False, "hidden": False, "watched": False, "place": 0, "progress": 0, "seen_duration": None,
            "seen_at": None})
        self.assertEqual((opened["more"], opened["related"], self.asked), ([], [], ["walkingFilm"]))

    def test_its_description_is_there_at_once(self):
        self.card("walkingFilm")
        self.assertEqual(self.app.description("walkingFilm"),
                         {"text": "Map: https://example.com", "upload_date": "20251206", "views": 462310})
        self.assertEqual(self.asked, ["walkingFilm"])

    def test_it_is_kept_like_a_search_result(self):
        self.card("walkingFilm")
        self.play("walkingFilm", 600)
        self.assertEqual((self.list("history"), self.shelf("continue")), (["walkingFilm"], ["walkingFilm"]))
        with self.app.connect() as con:
            self.assertEqual([dict(row) for row in con.execute("SELECT * FROM found_videos")], [{
                "vid": "walkingFilm", "title": "Un far în furtună", "channel": "Sea Stories",
                "channel_id": "UCseaSeaSeaSeaSeaSeaSeaA", "duration": 1201, "views": 462310,
                "published": self.uploaded, "found_at": self.now}])

    def test_youtube_leaves_fields_out(self):
        self.about["walkingFilm"] = {}
        card = self.card("walkingFilm")
        self.assertEqual([card[key] for key in ("title", "channel", "duration", "views", "published")],
                         ["", None, None, None, None])
        self.assertEqual(self.app.description("walkingFilm"), {"text": "", "upload_date": None, "views": None})

    def test_a_refusal_says_the_reason_and_is_asked_again(self):
        self.about["premiere001"] = RuntimeError("[youtube] premiere001: Premieres in 3 hours")
        self.assertEqual(self.refused("premiere001"),
                         (404, "Could not open that video: [youtube] premiere001: Premieres in 3 hours"))
        self.about["premiere001"] = self.about["walkingFilm"]
        self.assertEqual(self.card("premiere001")["title"], "Un far în furtună")

    def test_an_id_that_cannot_exist_is_not_asked_for(self):
        for vid in ("walkingFil", "walkingFilm0", "walking.Fil", "walking%20Fi"):
            self.assertEqual(self.refused(vid), (404, "Unknown video"), vid)
        self.assertEqual(self.asked, [])

    def test_a_video_from_a_list_is_not_asked_for(self):
        clock, = self.follow("Bench Notes", 1)
        self.find("clockFilm01")
        self.assertEqual([self.card(vid)["source"] for vid in (clock, "clockFilm01")], ["sub", "yt"])
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
