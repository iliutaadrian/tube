"""Where a video was left, and when it counts as watched."""
import unittest

from tube_case import TubeCase, tube


class Place(TubeCase):
    def stored_by_the_old_server(self, vid, progress, duration):
        with self.app.connect() as con:
            con.execute("INSERT INTO state (vid, progress, duration, updated_at) VALUES (?,?,?,?)",
                        (vid, progress, duration, self.now))

    def test_a_long_video_is_finished_3_minutes_before_its_end(self):
        self.assertEqual([tube.finished(at, 1200) for at in (1019, 1020, 1200)], [False, True, True])

    def test_a_short_video_is_finished_in_its_last_fifth(self):
        self.assertEqual([tube.finished(at, 300) for at in (239, 240)], [False, True])

    def test_a_video_of_unknown_length_is_never_finished(self):
        self.assertEqual([tube.finished(5000, length) for length in (None, 0)], [False, False])

    def test_a_video_has_a_place_after_30_seconds(self):
        self.assertEqual([tube.place(at, 1200) for at in (0, 30, 31)], [0, 0, 31])

    def test_a_finished_video_has_no_place(self):
        self.assertEqual([tube.place(at, 1200) for at in (1019, 1020)], [1019, 0])

    def test_a_card_says_where_to_go_on(self):
        self.find("startedOne1")
        self.play("startedOne1", 612.5)
        card = self.card("startedOne1")
        self.assertEqual({key: card[key] for key in ("watched", "place", "progress", "seen_duration", "hidden")},
                         {"watched": False, "place": 612.5, "progress": 612.5, "seen_duration": 1200, "hidden": False})

    def test_a_card_of_an_untouched_video(self):
        self.find("untouched01")
        card = self.card("untouched01")
        self.assertEqual({key: card[key] for key in ("watched", "place", "progress", "seen_duration", "hidden")},
                         {"watched": False, "place": 0, "progress": 0, "seen_duration": None, "hidden": False})

    def test_a_card_says_that_the_video_was_taken_off_home(self):
        self.find("removedOne1")
        self.app.set_state({"vid": "removedOne1", "hidden": True})
        self.assertIs(self.card("removedOne1")["hidden"], True)

    def test_an_old_row_without_a_mark_is_watched_when_it_stopped_at_the_end(self):
        self.find("oldFinished", "oldStarted1")
        self.stored_by_the_old_server("oldFinished", 1100, 1200)
        self.stored_by_the_old_server("oldStarted1", 900, 1200)
        self.assertEqual([(self.card(vid)["watched"], self.card(vid)["place"]) for vid in ("oldFinished", "oldStarted1")],
                         [(True, 0), (False, 900)])

    def test_continue_watching_holds_what_has_a_place(self):
        self.find("oldFinished", "oldStarted1", "lookedInto1")
        self.stored_by_the_old_server("oldFinished", 1100, 1200)
        self.stored_by_the_old_server("oldStarted1", 900, 1200)
        self.stored_by_the_old_server("lookedInto1", 30, 1200)
        self.assertEqual(self.shelf("continue"), ["oldStarted1"])


if __name__ == "__main__":
    unittest.main()
