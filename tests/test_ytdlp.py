"""How yt-dlp is run, and what is said when it fails. Small scripts stand for yt-dlp."""
import subprocess
import sys
import unittest
from unittest import mock

from tube_case import tube

BOT_WALL = ("[youtube] walkingFilm: Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies for "
            "the authentication. See  https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp  "
            "for how to manually pass cookies. Also see  "
            "https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies  "
            "for tips on effectively exporting YouTube cookies")


def python(code):
    return [sys.executable, "-c", code]


class Run(unittest.TestCase):
    def failure(self, cmd):
        with self.assertRaises(RuntimeError) as caught:
            tube.run_ytdlp(cmd, timeout=20)
        return str(caught.exception)

    def test_returns_the_output(self):
        self.assertEqual(tube.run_ytdlp(python("print('first'); print('last')"), timeout=20), "first\nlast")

    def test_a_failure_says_the_beginning_of_the_last_reason(self):
        said = f"WARNING: slow answer\nERROR: Unable to download API page\nERROR: {BOT_WALL}\n"
        reason = self.failure(python(f"import sys; print('null'); sys.exit({said!r})"))
        self.assertEqual((reason, len(reason)), (BOT_WALL[:300], 300))

    def test_a_failure_without_that_word_is_told_whole(self):
        self.assertEqual(self.failure(python("import sys; sys.exit('yt-dlp: error: no such option: --flat')")),
                         "yt-dlp: error: no such option: --flat")

    def test_no_output_is_a_failure(self):
        self.assertEqual(self.failure(python("print()")), "yt-dlp failed")

    def test_a_timeout_does_not_show_the_command(self):
        with self.assertRaises(RuntimeError) as caught:
            tube.run_ytdlp(python("import time; time.sleep(20)"), timeout=0.2)
        self.assertEqual(str(caught.exception), "YouTube did not answer in 0.2 seconds")

    def test_a_search_waits_30_seconds(self):
        def silent(cmd, timeout, **how):
            raise subprocess.TimeoutExpired(cmd, timeout)
        with mock.patch.object(tube.subprocess, "run", silent):
            with self.assertRaisesRegex(RuntimeError, "^YouTube did not answer in 30 seconds$"):
                tube.ytdlp_search(["yt-dlp"], "lighthouse", 20)

    def test_every_call_says_the_reason(self):
        ytdlp = python(f"import sys; sys.exit('ERROR: {BOT_WALL[:40]}')")
        for call in (lambda: tube.ytdlp_list(ytdlp, "https://www.youtube.com/@benchnotes/videos", 30),
                     lambda: tube.ytdlp_search(ytdlp, "lighthouse", 20),
                     lambda: tube.ytdlp_download(ytdlp, "walkingFilm", "/nowhere", "/nowhere/tmp"),
                     lambda: tube.ytdlp_describe(ytdlp, "walkingFilm")):
            with self.assertRaises(RuntimeError) as caught:
                call()
            self.assertEqual(str(caught.exception), BOT_WALL[:40].strip())


if __name__ == "__main__":
    unittest.main()
