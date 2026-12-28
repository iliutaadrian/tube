"""The description is text only. A fake yt-dlp answers, and refuses when it is asked to unlock video formats."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
import tube

# Tells the fields that the template asks for, like yt-dlp.
FAKE_YTDLP = """
import json, re, sys
args = sys.argv[1:]
if args[-1].endswith("removed0000"):
    sys.exit("ERROR: [youtube] removed0000: Video unavailable")
if "--no-js-runtimes" not in args:
    sys.exit("started a JavaScript runtime for a description")
video = {"title": "Plywood clock", "channel": "Bench Notes", "channel_id": "UCbenchNotesbenchNotesAA", "duration": 754,
         "description": "Links:\\nhttps://example.com", "upload_date": "20250510", "timestamp": 1746885600,
         "view_count": 31765, "like_count": 902}
fields = re.fullmatch(r"%\\(\\.\\{(.+)\\}\\)j", args[args.index("--print") + 1]).group(1).split(",")
print(json.dumps({field: video[field] for field in fields}))
"""


class Describe(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        script = os.path.join(self.dir.name, "fake_ytdlp.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(FAKE_YTDLP)
        self.cmd = [sys.executable, script]

    def test_reads_the_text_and_the_facts_without_a_javascript_runtime(self):
        self.assertEqual(tube.ytdlp_describe(self.cmd, "dQw4w9WgXcQ"), {
            "title": "Plywood clock", "channel": "Bench Notes", "channel_id": "UCbenchNotesbenchNotesAA",
            "duration": 754, "description": "Links:\nhttps://example.com", "upload_date": "20250510",
            "timestamp": 1746885600, "view_count": 31765})

    def test_an_unavailable_video_is_an_error_not_an_empty_description(self):
        with self.assertRaisesRegex(RuntimeError, "Video unavailable"):
            tube.ytdlp_describe(self.cmd, "removed0000")


if __name__ == "__main__":
    unittest.main()
