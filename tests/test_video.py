"""The video page: also for a video that was in no list, and what to watch after it."""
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


class MoreOfItsChannel(TubeCase):
    def more(self, vid):
        return [v["vid"] for v in self.app.video(vid)["more"]]

    def test_first_the_next_upload_then_the_newest(self):
        vids = self.follow("Bench Notes", *range(1, 11), in_feed=3)
        self.follow("Daily Vlog", 0.5, 8.5)
        self.assertEqual(self.more(vids[8]), [vids[7], *vids[:5]])

    def test_the_newest_upload_has_no_next_one(self):
        vids = self.follow("Bench Notes", *range(1, 9))
        self.assertEqual(self.more(vids[0]), vids[1:7])

    def test_the_next_upload_is_there_once(self):
        vids = self.follow("Bench Notes", 1, 2, 3, 4)
        self.assertEqual(self.more(vids[2]), [vids[1], vids[0], vids[3]])

    def test_what_was_opened_or_taken_off_home_is_left_out(self):
        vids = self.follow("Bench Notes", *range(1, 8))
        self.play(vids[0], 31)
        self.play(vids[1], 30)
        self.app.set_state({"vid": vids[2], "watched": True})
        self.app.set_state({"vid": vids[3], "hidden": True})
        self.assertEqual(self.more(vids[6]), [vids[5], vids[1], vids[4]])

    def test_after_an_opened_next_upload_the_newest_is_first(self):
        vids = self.follow("Bench Notes", *range(1, 6))
        self.play(vids[3], 31)
        self.assertEqual(self.more(vids[4]), vids[:3])

    def test_a_search_that_finds_it_too_changes_nothing(self):
        vids = self.follow("Bench Notes", 1, 2)
        self.find(vids[0])
        card = self.card(vids[0])
        self.assertEqual((card["source"], card["title"], card["channel_id"]),
                         ("sub", "Dovetail jig, part " + vids[0], self.listed["id"]))
        self.assertEqual(self.more(vids[0]), [vids[1]])


class MoreOfItsInterest(TubeCase):
    def related(self, vid):
        return [v["vid"] for v in self.app.video(vid)["related"]]

    def test_the_first_six_others_in_youtubes_order(self):
        vids = [f"clockFilm{n:02}" for n in (7, 3, 8, 1, 9, 2, 5, 4)]
        self.interest("clocks", *vids)
        self.interest("boats", "boatFilm001")
        self.assertEqual(self.related(vids[2]), [*vids[:2], *vids[3:7]])
        self.assertEqual(self.related("boatFilm001"), [])

    def test_what_was_opened_or_taken_off_home_is_left_out(self):
        vids = [f"clockFilm{n:02}" for n in range(6)]
        self.interest("clocks", *vids)
        self.play(vids[0], 31)
        self.play(vids[1], 30)
        self.app.set_state({"vid": vids[2], "watched": True})
        self.app.set_state({"vid": vids[3], "hidden": True})
        self.assertEqual(self.related(vids[5]), [vids[1], vids[4]])

    def test_a_video_of_two_interests_counts_once(self):
        vids = [f"clockFilm{n:02}" for n in range(8)]
        self.interest("clocks", *vids)
        self.interest("woodwork", *vids)
        self.assertEqual(self.related(vids[7]), vids[:6])


if __name__ == "__main__":
    unittest.main()
