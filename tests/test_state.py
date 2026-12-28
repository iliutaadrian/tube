"""Where a video was left, when it counts as watched, and when it was last seen."""
import contextlib
import os
import sqlite3
import unittest

from tube_case import TubeCase, tube

OLD_DATABASE = """
CREATE TABLE state (
  vid TEXT PRIMARY KEY, liked INTEGER NOT NULL DEFAULT 0, later INTEGER NOT NULL DEFAULT 0,
  hidden INTEGER NOT NULL DEFAULT 0, watched_at INTEGER, progress REAL NOT NULL DEFAULT 0,
  duration REAL, updated_at INTEGER NOT NULL
);
INSERT INTO state (vid, progress, duration, updated_at) VALUES ('startedOne1', 612.5, 1200, 1766700000);
INSERT INTO state (vid, watched_at, updated_at) VALUES ('markedOne01', 1766700100, 1766700200);
INSERT INTO state (vid, liked, updated_at) VALUES ('likedOnly01', 1, 1766700300);
"""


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
        cards = [self.card("oldFinished"), self.card("oldStarted1")]
        self.assertEqual([(card["watched"], card["place"]) for card in cards], [(True, 0), (False, 900)])

    def test_continue_watching_holds_what_has_a_place(self):
        self.find("oldFinished", "oldStarted1", "lookedInto1")
        self.stored_by_the_old_server("oldFinished", 1100, 1200)
        self.stored_by_the_old_server("oldStarted1", 900, 1200)
        self.stored_by_the_old_server("lookedInto1", 30, 1200)
        self.assertEqual(self.shelf("continue"), ["oldStarted1"])


class SeenAt(TubeCase):
    def seen_at(self, app):
        with app.connect() as con:
            return {r["vid"]: r["seen_at"] for r in con.execute("SELECT vid, seen_at FROM state")}

    def test_playing_sets_it(self):
        self.play("startedOne1", 15)
        self.now += 15
        self.assertEqual(self.play("startedOne1", 30)["seen_at"], self.now)

    def test_a_mark_sets_it(self):
        self.assertEqual(self.app.set_state({"vid": "markedOne01", "watched": True})["seen_at"], self.now)

    def test_nothing_else_moves_it(self):
        seen = self.play("startedOne1", 612)["seen_at"]
        for change in ({"liked": True}, {"later": True}, {"hidden": True}, {"watched": False}):
            self.now += 60
            self.assertEqual(self.app.set_state({"vid": "startedOne1", **change})["seen_at"], seen, change)

    def test_a_video_that_never_played_has_none(self):
        self.find("untouched01")
        self.assertIsNone(self.card("untouched01")["seen_at"])
        self.assertIsNone(self.app.set_state({"vid": "untouched01", "liked": True})["seen_at"])

    def test_history_is_in_the_order_of_seeing(self):
        self.find("seenFirst01", "seenSecond1", "neverSeen01")
        for vid in ("seenFirst01", "seenSecond1"):
            self.now += 60
            self.play(vid, 612)
        for vid in ("seenFirst01", "neverSeen01"):
            self.now += 60
            self.app.set_state({"vid": vid, "liked": True})
        self.assertEqual(self.list("history"), ["seenSecond1", "seenFirst01"])

    def test_liked_and_watch_later_are_in_the_order_of_the_last_change(self):
        self.find("savedFirst1", "savedSecond")
        for vid in ("savedFirst1", "savedSecond"):
            self.now += 60
            self.app.set_state({"vid": vid, "liked": True, "later": True})
        self.assertEqual((self.list("liked"), self.list("later")), (["savedSecond", "savedFirst1"],) * 2)

    def test_an_old_database_gets_the_column_and_its_values(self):
        folder = os.path.join(self.dir.name, "old")
        os.mkdir(folder)
        with contextlib.closing(sqlite3.connect(os.path.join(folder, "state.db"))) as con:
            con.executescript(OLD_DATABASE)
        self.assertEqual(self.seen_at(tube.App({"data_dir": folder})),
                         {"startedOne1": 1766700000, "markedOne01": 1766700200, "likedOnly01": None})

    def test_every_start_fills_the_rows_of_an_older_server_and_leaves_the_others(self):
        seen = self.play("startedOne1", 612)["seen_at"]
        self.now += 3600
        self.app.set_state({"vid": "startedOne1", "liked": True})
        with self.app.connect() as con:
            con.execute("INSERT INTO state (vid, progress, duration, updated_at) VALUES ('afterReturn', 300, 1200, ?)",
                        (self.now,))
        self.start()
        self.assertEqual(self.seen_at(self.app), {"startedOne1": seen, "afterReturn": self.now})


if __name__ == "__main__":
    unittest.main()
