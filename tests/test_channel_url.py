"""What you can type to subscribe to a channel."""
import unittest

from tube_case import tube

CHANNEL = "UCbenchNotesbenchNotesAA"


class ChannelUrl(unittest.TestCase):
    def test_an_id_a_handle_or_an_address(self):
        for typed, path in ((f" {CHANNEL} ", f"channel/{CHANNEL}"), ("@bench.notes", "@bench.notes"),
                            (f"https://m.youtube.com/channel/{CHANNEL}/featured?view=0", f"channel/{CHANNEL}"),
                            ("http://youtube.com/user/benchnotes", "user/benchnotes")):
            self.assertEqual(tube.channel_url(typed), f"https://www.youtube.com/{path}/videos")

    def test_anything_else_is_refused(self):
        for typed in (None, "bench notes", CHANNEL[:-1], CHANNEL + "A",
                      f"https://www.youtube.com/channel/{CHANNEL[:-1]}", f"https://example.com/channel/{CHANNEL}"):
            with self.assertRaises(tube.HttpError) as caught:
                tube.channel_url(typed)
            self.assertEqual((caught.exception.status, str(caught.exception)),
                             (400, "That is not the address or @name of a channel"))


if __name__ == "__main__":
    unittest.main()
