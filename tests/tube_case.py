"""A Tube on an empty data folder, with a clock that the test moves. The fakes stand for YouTube."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
import tube


class TubeCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.now = 1766966400  # 2025-12-29 00:00 UTC
        clock = mock.patch.object(tube.time, "time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.results = []
        self.start()

    def start(self):
        self.app = tube.App({"data_dir": self.dir.name}, search=lambda query, limit: self.results)

    def find(self, *vids):
        """These videos were search results."""
        self.results = [{"vid": vid, "title": "Lighthouse, part " + vid, "channel": "Sea Stories",
                         "channel_id": "UCseaSeaSeaSeaSeaSeaSeaA", "duration": 1201, "views": 462310} for vid in vids]
        self.app.search({"q": "lighthouse"})

    def play(self, vid, progress, duration=1200):
        return self.app.set_state({"vid": vid, "progress": progress, "duration": duration})

    def list(self, kind):
        return [v["vid"] for v in self.app.listing({"kind": kind})["videos"]]

    def card(self, vid):
        return self.app.video(vid)["video"]

    def shelf(self, key):
        return [v["vid"] for s in self.app.home()["shelves"] if s["id"] == key for v in s["videos"]]
