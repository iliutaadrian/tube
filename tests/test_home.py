"""The shelves of Home and the lists behind them."""
import unittest

from tube_case import DAY, TubeCase, tube


class Shelves(TubeCase):
    def test_their_order_titles_and_links(self):
        self.follow("BenchNotes", 1)
        self.interest("woodworking jigs", "jigIdea0001")
        self.find("startedOne1", "savedOne001")
        self.play("startedOne1", 612)
        self.app.set_state({"vid": "savedOne001", "later": True})
        shelves = [(s["id"], s["title"], s["link"], s["videos"][0]["vid"]) for s in self.app.home()["shelves"]]
        self.assertEqual(shelves, [("continue", "Continue watching", "#/history/unfinished", "startedOne1"),
                                   ("subs", "New from your channels", "#/subs", "BenchN00000"),
                                   ("later", "Watch later", "#/later", "savedOne001"),
                                   ("foryou", "For you", "#/foryou", "jigIdea0001")])

    def test_an_empty_shelf_is_left_out(self):
        self.assertEqual(self.app.home(), {"shelves": []})
        self.interest("woodworking jigs", "jigIdea0001")
        self.assertEqual([s["id"] for s in self.app.home()["shelves"]], ["foryou"])


class ContinueWatching(TubeCase):
    def start_videos(self, count):
        vids = [f"started{n:04}" for n in range(count)]
        self.find(*vids)
        for vid in vids:
            self.now += 60
            self.play(vid, 612)
        return vids

    def test_the_4_that_played_last(self):
        oldest = self.start_videos(5)[0]
        self.now += 60
        self.app.set_state({"vid": oldest, "liked": True})
        self.assertEqual(self.shelf("continue"), ["started0004", "started0003", "started0002", "started0001"])

    def test_two_weeks_is_the_limit(self):
        older, newer = self.start_videos(2)
        self.now += 14 * DAY - 30
        self.assertEqual(self.shelf("continue"), [newer])

    def test_a_watched_or_removed_video_is_gone(self):
        watched, removed, left = self.start_videos(3)
        self.app.set_state({"vid": watched, "watched": True})
        self.app.set_state({"vid": removed, "hidden": True})
        self.assertEqual(self.shelf("continue"), [left])

    def test_a_video_that_has_no_card_takes_no_place(self):
        vids = self.start_videos(4)
        self.play("notInTube01", 612)
        self.assertEqual(sorted(self.shelf("continue")), vids)


class NewUploads(TubeCase):
    def test_at_most_2_of_a_channel(self):
        daily = self.follow("DailyVlog", 0.1, 1.1, 2.1)
        weekly = self.follow("BenchNotes", 3, 10)
        self.assertEqual(self.shelf("subs"), daily[:2] + weekly)

    def test_at_most_8_newest_first(self):
        uploads = {}
        for n, name in enumerate(["Alpine", "Bridge", "Clocks", "Dovetail", "Engine"]):
            for vid, age in zip(self.follow(name, n + 0.1, 9 - n), (n + 0.1, 9 - n)):
                uploads[vid] = age
        self.assertEqual(self.shelf("subs"), sorted(uploads, key=uploads.get)[:8])

    def test_two_weeks_is_the_limit(self):
        newer, older = self.follow("BenchNotes", 13.99, 14.01)
        self.assertEqual(self.shelf("subs"), [newer])

    def test_an_opened_upload_makes_room_for_the_next(self):
        first, second, third = self.follow("BenchNotes", 1, 2, 3)
        self.play(first, 30)
        self.assertEqual(self.shelf("subs"), [first, second])
        self.play(first, 31)
        self.assertEqual(self.shelf("subs"), [second, third])

    def test_a_watched_or_removed_upload_is_gone(self):
        watched, removed, left = self.follow("BenchNotes", 1, 2, 3)
        self.app.set_state({"vid": watched, "watched": True})
        self.app.set_state({"vid": removed, "hidden": True})
        self.assertEqual(self.shelf("subs"), [left])

    def test_an_estimated_date_is_not_shown(self):
        self.follow("BenchNotes", 1, 2, in_feed=0)
        self.assertEqual(self.shelf("subs"), [])


class WatchLater(TubeCase):
    def save(self, *vids):
        for vid in vids:
            self.now += 60
            self.app.set_state({"vid": vid, "later": True})

    def test_the_4_saved_last(self):
        vids = [f"savedOne{n:03}" for n in range(5)]
        self.find(*vids)
        self.save(*vids)
        self.assertEqual(self.shelf("later"), ["savedOne004", "savedOne003", "savedOne002", "savedOne001"])

    def test_a_video_removed_from_home_stays_only_on_the_watch_later_page(self):
        vids = [f"savedOne{n:03}" for n in range(5)]
        self.find(*vids)
        self.save(*vids)
        self.app.set_state({"vid": "savedOne003", "hidden": True})
        self.assertEqual(self.shelf("later"), ["savedOne004", "savedOne002", "savedOne001", "savedOne000"])
        self.assertEqual(sorted(self.list("later")), vids)

    def test_a_started_video_removed_from_home_does_not_move_to_watch_later(self):
        self.find("startedOne1", "savedOne001")
        self.save("startedOne1", "savedOne001")
        self.play("startedOne1", 612)
        self.app.set_state({"vid": "startedOne1", "hidden": True})
        self.assertEqual(self.shelf("continue"), [])
        self.assertEqual(self.shelf("later"), ["savedOne001"])

    def test_a_video_stands_only_under_continue_watching(self):
        vids = ["startedOne1", "savedOne001", "savedOne002", "savedOne003", "savedOne004"]
        self.find(*vids)
        self.save(*vids)
        self.play("startedOne1", 612)
        self.assertEqual(self.shelf("continue"), ["startedOne1"])
        self.assertEqual(self.shelf("later"), ["savedOne004", "savedOne003", "savedOne002", "savedOne001"])


class ForYou(TubeCase):
    def test_home_shows_the_first_4(self):
        vids = [f"jigIdea{n:04}" for n in range(5)]
        self.interest("woodworking jigs", *vids)
        self.assertEqual(self.shelf("foryou"), vids[:4])

    def test_an_opened_video_leaves_home_and_the_page(self):
        interest = self.interest("woodworking jigs", "jigIdea0001", "jigIdea0002")
        self.play("jigIdea0001", 30)
        self.assertEqual(self.shelf("foryou"), ["jigIdea0001", "jigIdea0002"])
        self.play("jigIdea0001", 31)
        self.assertEqual(self.shelf("foryou"), ["jigIdea0002"])
        for query in ({}, {"interest": str(interest)}):
            self.assertEqual([v["vid"] for v in self.app.for_you(query)["videos"]], ["jigIdea0002"], query)

    def test_a_watched_or_removed_video_is_gone(self):
        self.interest("woodworking jigs", "jigIdea0001", "jigIdea0002", "jigIdea0003")
        self.app.set_state({"vid": "jigIdea0001", "watched": True})
        self.app.set_state({"vid": "jigIdea0002", "hidden": True})
        self.assertEqual(self.shelf("foryou"), ["jigIdea0003"])


class Unfinished(TubeCase):
    def test_it_goes_back_further_than_home(self):
        self.find("startedOne1")
        self.play("startedOne1", 612)
        self.now += 30 * DAY
        self.assertEqual((self.shelf("continue"), self.list("unfinished")), ([], ["startedOne1"]))

    def test_only_what_has_a_place_and_was_not_removed(self):
        vids = ["lookedInto1", "finishedOne", "markedOne01", "removedOne1", "startedOne1"]
        self.find(*vids)
        for vid, at in zip(vids, (30, 1034, 612, 612, 612)):
            self.play(vid, at)
        self.app.set_state({"vid": "markedOne01", "watched": True})
        self.app.set_state({"vid": "removedOne1", "hidden": True})
        self.assertEqual(self.list("unfinished"), ["startedOne1"])

    def test_what_played_last_comes_first(self):
        self.find("startedOne1", "nextStarted")
        for vid in ("startedOne1", "nextStarted"):
            self.now += 60
            self.play(vid, 612)
        self.app.set_state({"vid": "startedOne1", "liked": True})
        self.assertEqual(self.list("unfinished"), ["nextStarted", "startedOne1"])

    def test_it_comes_in_pages(self):
        vids = [f"started{n:04}" for n in range(49)]
        self.find(*vids)
        for vid in vids:
            self.now += 60
            self.play(vid, 612)
        first = self.app.listing({"kind": "unfinished"})
        self.assertEqual(([v["vid"] for v in first["videos"]], first["next"]), (vids[:0:-1], 48))
        rest = self.app.listing({"kind": "unfinished", "offset": "48"})
        self.assertEqual(([v["vid"] for v in rest["videos"]], rest["next"]), (["started0000"], None))

    def test_an_unknown_list_is_refused(self):
        with self.assertRaisesRegex(tube.HttpError, "later, liked, history or unfinished"):
            self.app.listing({"kind": "paused"})


if __name__ == "__main__":
    unittest.main()
