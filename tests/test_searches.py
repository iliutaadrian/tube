"""The searches worth remembering: the page sends the words when a result was opened."""
import unittest

from tube_case import TubeCase, tube


class Clean(TubeCase):
    def test_single_spaces(self):
        self.assertEqual(tube.clean("  plywood \t clock\n"), "plywood clock")

    def test_100_characters_at_most(self):
        self.assertEqual((tube.clean("ș" * 100), tube.clean("ș" * 101)), ("ș" * 100, "ș" * 100))

    def test_the_cut_leaves_no_space_at_the_end(self):
        self.assertEqual(tube.clean("ș" * 99 + " far"), "ș" * 99)

    def test_anything_but_text_is_empty(self):
        self.assertEqual([tube.clean(value) for value in (None, 7, ["togi"])], ["", "", ""])

    def test_an_interest_is_cleaned_too(self):
        self.assertEqual(self.app.add_interest("  plywood   clock ")["name"], "plywood clock")
        with self.assertRaisesRegex(tube.HttpError, "2 to 60 characters"):
            self.app.add_interest(None)


class Remembered(TubeCase):
    SEVEN = ["lighthouse", "brașov", "plywood clock", "togi", "bach", "dovetail jig", "ferry"]

    def remember(self, *searches):
        for words in searches:
            self.now += 60
            answer = self.app.set_search(words, remembered=True)
        return answer["searches"]

    def forget(self, words):
        return self.app.set_search(words, remembered=False)["searches"]

    def test_the_six_newest(self):
        self.assertEqual(self.remember(*self.SEVEN),
                         ["ferry", "dovetail jig", "bach", "togi", "plywood clock", "brașov"])

    def test_the_same_words_move_to_the_top_in_the_newest_spelling(self):
        self.remember("togi", "lighthouse", "brașov")
        self.assertEqual(self.remember(" TOGI "), ["TOGI", "brașov", "lighthouse"])

    def test_forgotten_words_make_room_for_an_older_search(self):
        self.remember(*self.SEVEN)
        self.assertEqual(self.forget("Togi "),
                         ["ferry", "dovetail jig", "bach", "plywood clock", "brașov", "lighthouse"])

    def test_forgetting_words_that_are_not_there(self):
        self.remember("togi")
        self.assertEqual(self.forget("tog"), ["togi"])

    def test_nothing_typed_is_refused(self):
        for words in ("", "  ", None, 7):
            for remembered in (True, False):
                with self.assertRaises(tube.HttpError) as caught:
                    self.app.set_search(words, remembered)
                self.assertEqual(caught.exception.status, 400)
        self.assertEqual(self.app.searches(), {"searches": []})

    def test_the_routes(self):
        self.app.cfg["token"] = "fitted-pinion-42"

        def ask(method, q, body):
            return self.app.api(method, "/api/searches", q, body, "fitted-pinion-42")
        self.assertEqual(ask("POST", {}, {"q": "brașov"}), (200, {"searches": ["brașov"]}))
        self.assertEqual(ask("GET", {}, {}), (200, {"searches": ["brașov"]}))
        self.assertEqual(ask("DELETE", {"q": "brașov"}, {}), (200, {"searches": []}))
        self.assertEqual(ask("DELETE", {}, {}), (400, {"error": "q required"}))


if __name__ == "__main__":
    unittest.main()
