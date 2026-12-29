"""How yt-dlp is run, and what is said when it fails. Small scripts stand for yt-dlp."""
import subprocess
import sys
import unittest
from unittest import mock

from tube_case import tube

BOT_WALL = ("Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies for the authentication. "
            "See  https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp  "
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
        said = f"WARNING: slow answer\nERROR: Unable to download API page\nERROR: [youtube] walkingFilm: {BOT_WALL}\n"
        reason = self.failure(python(f"import sys; print('null'); sys.exit({said!r})"))
        self.assertEqual((reason, len(reason)), (BOT_WALL[:300], 300))

    def test_the_name_of_the_extractor_and_the_id_are_left_out(self):
        for said, reason in (
                ("[youtube] walk-ngF_lm: Private video", "Private video"),
                ("[youtube:tab] UCbenchNotesbenchNotesAA: Unable to download API page", "Unable to download API page"),
                ("[youtube:tab] @benchnotes: HTTP Error 404: Not Found", "@benchnotes: HTTP Error 404: Not Found"),
                ("[generic] Unable to download webpage", "Unable to download webpage"),
                ("unable to write data: [Errno 28] No space left on device",) * 2):
            self.assertEqual(self.failure(python(f"import sys; sys.exit({'ERROR: ' + said!r})")), reason)

    def test_a_failure_without_that_word_is_told_whole(self):
        self.assertEqual(self.failure(python("import sys; sys.exit('yt-dlp: error: no such option: --flat')")),
                         "yt-dlp: error: no such option: --flat")

    def test_a_crash_keeps_its_end(self):
        """yt-dlp stops with a traceback now and then: the reason stands in its last line."""
        frame = '  File "/usr/lib/python3/site-packages/yt_dlp/YoutubeDL.py", line 1650, in wrapper\n    return func(self, *args)\n'
        last = "OSError: [Errno 30] Read-only file system: '/home/bench/.cache/yt-dlp'"
        crash = "Traceback (most recent call last):\n" + frame * 8 + last
        reason = self.failure(python(f"import sys; sys.exit({crash!r})"))
        self.assertEqual((reason, len(reason)), (crash[-300:], 300))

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
        ytdlp = python("import sys; sys.exit('ERROR: [youtube] walkingFilm: Private video')")
        for call in (lambda: tube.ytdlp_list(ytdlp, "https://www.youtube.com/@benchnotes/videos", 30),
                     lambda: tube.ytdlp_search(ytdlp, "lighthouse", 20),
                     lambda: tube.ytdlp_download(ytdlp, "walkingFilm", "/nowhere", "/nowhere/tmp"),
                     lambda: tube.ytdlp_describe(ytdlp, "walkingFilm")):
            with self.assertRaises(RuntimeError) as caught:
                call()
            self.assertEqual(str(caught.exception), "Private video")


if __name__ == "__main__":
    unittest.main()
