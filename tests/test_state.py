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
CREATE TABLE found_videos (
  vid TEXT PRIMARY KEY, title TEXT NOT NULL, channel TEXT, channel_id TEXT, duration REAL, views INTEGER,
  found_at INTEGER NOT NULL
);
INSERT INTO found_videos (vid, title, found_at) VALUES ('startedOne1', 'The Quietest Room', 1766600000);
"""


class StateCase(TubeCase):
    def stored_by_the_old_server(self, vid, progress, duration):
        with self.app.connect() as con:
            con.execute("INSERT INTO state (vid, progress, duration, updated_at) VALUES (?,?,?,?)",
                        (vid, progress, duration, self.now))

    def row(self, vid):
        with self.app.connect() as con:
            return dict(con.execute("SELECT * FROM state WHERE vid = ?", (vid,)).fetchone())


class Place(StateCase):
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
        self.start()
        self.assertEqual(self.shelf("continue"), ["oldStarted1"])


class Reports(StateCase):
    """What the player sends every few seconds."""

    def test_a_video_becomes_watched_in_its_last_minutes(self):
        self.app.set_state({"vid": "walkingFilm", "later": True})
        self.assertEqual(self.play("walkingFilm", 1019)["watched"], False)
        self.now += 15
        self.play("walkingFilm", 1034)
        self.assertEqual(self.row("walkingFilm"), {
            "vid": "walkingFilm", "liked": 0, "later": 0, "hidden": 0, "watched_at": self.now, "progress": 1034,
            "duration": 1200, "updated_at": self.now, "seen_at": self.now})

    def test_it_stays_on_watch_later_until_then(self):
        self.app.set_state({"vid": "walkingFilm", "later": True})
        self.assertEqual(self.play("walkingFilm", 1019)["later"], True)

    def test_the_length_of_an_earlier_report_counts(self):
        self.play("walkingFilm", 612)
        self.app.set_state({"vid": "walkingFilm", "progress": 1034})
        self.assertEqual(self.row("walkingFilm")["watched_at"], self.now)

    def test_a_finished_video_can_be_saved_again_while_it_runs_out(self):
        self.play("walkingFilm", 1034)
        self.app.set_state({"vid": "walkingFilm", "later": True})
        self.assertIs(self.play("walkingFilm", 1049)["later"], True)

    def test_a_watched_video_that_plays_again_is_watched_and_has_a_place(self):
        self.find("walkingFilm")
        self.play("walkingFilm", 1034)
        self.play("walkingFilm", 61)
        card = self.card("walkingFilm")
        self.assertEqual((card["watched"], card["place"]), (True, 61))
        self.assertEqual(self.shelf("continue"), [])

    def test_seeing_it_to_the_end_again_takes_it_off_watch_later_again(self):
        self.play("walkingFilm", 1034)
        self.app.set_state({"vid": "walkingFilm", "later": True})
        self.play("walkingFilm", 61)
        self.now += 960
        self.play("walkingFilm", 1034)
        row = self.row("walkingFilm")
        self.assertEqual((row["later"], row["watched_at"]), (0, self.now))

    def test_an_old_row_without_a_mark_stays_watched_when_it_plays_again(self):
        self.stored_by_the_old_server("oldFinished", 1100, 1200)
        self.start()
        seen = self.now
        self.now += 86400
        again = self.play("oldFinished", 61)
        self.assertEqual((again["watched"], again["place"]), (True, 61))
        self.assertEqual(self.row("oldFinished")["watched_at"], seen)


class Marks(StateCase):
    """The button "Mark watched"."""

    def test_marking_forgets_the_place_and_watch_later(self):
        self.play("walkingFilm", 612)
        self.app.set_state({"vid": "walkingFilm", "later": True})
        self.now += 60
        self.app.set_state({"vid": "walkingFilm", "watched": True})
        self.assertEqual(self.row("walkingFilm"), {
            "vid": "walkingFilm", "liked": 0, "later": 0, "hidden": 0, "watched_at": self.now, "progress": 0,
            "duration": 1200, "updated_at": self.now, "seen_at": self.now})

    def test_marking_keeps_watch_later_when_told_to(self):
        self.assertIs(self.app.set_state({"vid": "walkingFilm", "watched": True, "later": True})["later"], True)

    def test_a_mark_with_an_empty_progress_is_made_by_hand(self):
        self.play("walkingFilm", 612)
        self.assertEqual(self.app.set_state({"vid": "walkingFilm", "watched": True, "progress": None})["progress"], 0)

    def test_taking_the_mark_back_leaves_a_video_that_was_never_opened(self):
        self.play("walkingFilm", 1034)
        self.app.set_state({"vid": "walkingFilm", "later": True})
        after = self.app.set_state({"vid": "walkingFilm", "watched": False})
        self.assertEqual((after["watched"], after["progress"], after["later"]), (False, 0, True))

    def test_the_mark_goes_and_the_place_comes_back(self):
        self.play("walkingFilm", 612)
        self.app.set_state({"vid": "walkingFilm", "watched": True})
        after = self.app.set_state({"vid": "walkingFilm", "watched": False, "progress": 612, "later": True})
        self.assertEqual((after["watched"], after["place"], after["later"]), (False, 612, True))

    def test_a_mark_with_progress_is_stored_as_it_comes(self):
        self.app.set_state({"vid": "fourHours01", "later": True})
        after = self.app.set_state({"vid": "fourHours01", "watched": True, "progress": 12960, "duration": 14400})
        self.assertEqual((after["watched"], after["progress"], after["place"], after["later"]),
                         (True, 12960, 12960, True))

    def test_the_answer_has_the_flags_of_the_card(self):
        self.find("walkingFilm")
        answer, card = self.play("walkingFilm", 612), self.card("walkingFilm")
        self.assertEqual(answer, {key: card[key] for key in (
            "vid", "liked", "later", "hidden", "watched", "place", "progress", "seen_duration", "seen_at")})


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

    def test_an_old_database_gets_the_new_columns_and_the_values(self):
        folder = os.path.join(self.dir.name, "old")
        os.mkdir(folder)
        with contextlib.closing(sqlite3.connect(os.path.join(folder, "state.db"))) as con:
            con.executescript(OLD_DATABASE)
        app = tube.App({"data_dir": folder})
        self.assertEqual(self.seen_at(app), {"startedOne1": 1766700000, "markedOne01": 1766700200, "likedOnly01": None})
        card = app.video("startedOne1")["video"]
        self.assertEqual((card["place"], card["published"]), (612.5, None))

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
