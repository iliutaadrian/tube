"""The search box: your own channels at once, YouTube after a few seconds."""
import unittest

from tube_case import DAY, TubeCase, tube


class Fold(unittest.TestCase):
    def test_small_letters_without_accents_or_signs(self):
        self.assertEqual(tube.fold("  Acoperișul   CASEI: „ploaie”, vânt?!"), " acoperisul casei ploaie vant")

    def test_every_way_to_write_a_letter_with_an_accent(self):
        self.assertEqual([tube.fold(word) for word in ("brașov", "braşov", "brașov", "BRAȘOV")], [" brasov"] * 4)

    def test_an_apostrophe_does_not_cut_a_word(self):
        self.assertEqual([tube.fold(word) for word in ("Don't", "don’t", "dont")], [" dont"] * 3)
        self.assertEqual(tube.fold("Rock 'n’ roll"), " rock n roll")

    def test_only_signs_are_no_words(self):
        self.assertEqual(tube.fold("?! % 🎄").split(), [])


class OwnChannels(TubeCase):
    def setUp(self):
        super().setUp()
        self.roof, self.clock, self.jig = self.follow("Bench Notes", 1, 2.05, 3, titles=[
            "Cum repari un acoperiș", "Plywood Clock, CNC and by Hand", "The 5 Minute Dovetail Jig"])

    def found(self, words):
        return [v["vid"] for v in self.app.search({"q": words, "in": "channels"})["subs"]]

    def test_a_typed_word_begins_a_word_of_the_title(self):
        self.assertEqual((self.found("ply"), self.found("wood")), ([self.clock], []))

    def test_capitals_and_accents_do_not_count(self):
        for words in ("acoperis", "ACOPERIȘ", "acoperiş", "Repari"):
            self.assertEqual(self.found(words), [self.roof], words)

    def test_apostrophes_do_not_count(self):
        vids = self.follow("Daily Vlog", 4, 5, 6, titles=[
            "Why I don't use a table saw", "You don’t need this", "Dont buy a cheap plane"])
        for words in ("dont", "don't", "don’t", "DON’T"):
            self.assertEqual(self.found(words), vids, words)

    def test_every_word_counts_in_any_order(self):
        self.assertEqual((self.found("jig dovetail"), self.found("jig clock")), ([self.jig], []))

    def test_a_word_may_be_from_the_channel_name(self):
        self.assertEqual(self.found("bench jig"), [self.jig])
        self.assertEqual(self.found("notes"), [self.roof, self.clock, self.jig])

    def test_only_signs_find_nothing(self):
        self.assertEqual((self.found("?!"), self.found("%"), self.found("")), ([], [], []))

    def test_the_24_newest_of_all_channels(self):
        daily = self.follow("Daily Vlog", *[n / 10 for n in range(25)], titles=[f"Clock {n}" for n in range(25)])
        self.assertEqual(self.found("clock"), daily[:21] + [self.clock] + daily[21:23])

    def test_the_older_ones_come_on_request(self):
        """`next` leads through all of them, and is null where they end: with 81, and with exactly as many as fit."""
        for channel, uploads, batches in (("Daily Vlog", 81, [24, 24, 24, 9]), ("Sea Stories", 48, [24, 24])):
            word = channel.split()[0]
            vids = self.follow(channel, *[n / 10 for n in range(uploads)], titles=["Low tide"] * uploads)
            answers, offset = [], 0
            while offset is not None:
                answers.append(self.app.search({"q": word, "in": "channels", "offset": str(offset)}))
                offset = answers[-1]["next"]
            self.assertEqual([len(answer["subs"]) for answer in answers], batches)
            self.assertEqual([v["vid"] for answer in answers for v in answer["subs"]], vids)

    def test_newest_first_by_the_date_on_the_card(self):
        vids = self.follow("Sea Stories", 4, 5, 6, 7, titles=["Clock"] * 4)
        with self.app.connect() as con:
            # In days ago: the date, and the place in the channel, guessed before there were dates.
            for vid, date, place in zip(vids, (365, None, 30, 30), (1.1, 2.5, 1.4, 1.3)):
                con.execute("UPDATE sub_videos SET published = ?, sort_key = ?, date_approx = 1 WHERE vid = ?",
                            (date and self.now - date * DAY, self.now - place * DAY, vid))
        self.assertEqual(self.found("clock"), [self.clock, vids[1], vids[3], vids[2], vids[0]])

    def test_youtube_is_not_asked(self):
        self.youtube_finds("clockFilm01")
        self.searched.clear()
        answer = self.app.search({"q": "clock", "in": "channels"})
        self.assertEqual([v["vid"] for v in answer.pop("subs")], [self.clock])
        self.assertEqual((answer, self.searched), ({"next": None, "youtube": [], "error": None}, []))


class Everywhere(TubeCase):
    def test_your_channels_and_youtube(self):
        clock, = self.follow("Bench Notes", 1, titles=["Plywood Clock"])
        self.youtube_finds("clockFilm01", "clockFilm02")
        answer = self.app.search({"q": "  plywood   clock "})
        self.assertEqual([[v["vid"] for v in answer[key]] for key in ("subs", "youtube")],
                         [[clock], ["clockFilm01", "clockFilm02"]])
        self.assertEqual((answer["error"], self.searched), (None, ["plywood clock"]))

    def test_your_channels_are_there_when_youtube_fails(self):
        clock, = self.follow("Bench Notes", 1, titles=["Plywood Clock"])
        self.results = RuntimeError("HTTP Error 503: Service Unavailable")
        answer = self.app.search({"q": "clock"})
        self.assertEqual(([v["vid"] for v in answer["subs"]], answer["youtube"], answer["error"]),
                         ([clock], [], "HTTP Error 503: Service Unavailable"))

    def test_no_words_ask_nothing(self):
        self.assertEqual(self.app.search({"q": "   "}), {"subs": [], "next": None, "youtube": [], "error": None})
        self.assertEqual(self.searched, [])


if __name__ == "__main__":
    unittest.main()
