"""A Tube on an empty data folder, with a clock that the test moves. The fakes stand for YouTube."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
import tube

DAY = 86400


class TubeCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.now = 1766966400  # 2025-12-29 00:00 UTC
        clock = mock.patch.object(tube.time, "time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.listed, self.feed, self.results = {}, {}, []
        self.start()

    def start(self):
        self.app = tube.App({"data_dir": self.dir.name}, list_channel=lambda url, limit: self.listed,
                            rss=lambda channel_id: self.feed, search=lambda query, limit: self.results)

    def follow(self, name, *ages, dated=True):
        """Subscribe to a channel with an upload for each age in days, newest first. Returns their ids."""
        vids = [f"{name[:6]:-<6}{n:05}" for n in range(len(ages))]
        self.listed = {"id": f"UC{name:-<22}", "name": name,
                       "entries": [{"vid": vid, "title": "Dovetail jig, part " + vid, "duration": 754} for vid in vids]}
        self.feed = {vid: (int(self.now - age * DAY), 900, "Plans") for vid, age in zip(vids, ages)} if dated else {}
        self.app.subscribe(self.listed["id"])
        return vids

    def youtube_finds(self, *vids):
        self.results = [{"vid": vid, "title": "Lighthouse, part " + vid, "channel": "Sea Stories",
                         "channel_id": "UCseaSeaSeaSeaSeaSeaSeaA", "duration": 1201, "views": 462310} for vid in vids]

    def find(self, *vids):
        """These videos were search results."""
        self.youtube_finds(*vids)
        self.app.search({"q": "lighthouse"})

    def interest(self, name, *vids):
        self.youtube_finds(*vids)
        return self.app.add_interest(name)["id"]

    def play(self, vid, progress, duration=1200):
        return self.app.set_state({"vid": vid, "progress": progress, "duration": duration})

    def list(self, kind):
        return [v["vid"] for v in self.app.listing({"kind": kind})["videos"]]

    def card(self, vid):
        return self.app.video(vid)["video"]

    def shelf(self, key):
        return [v["vid"] for s in self.app.home()["shelves"] if s["id"] == key for v in s["videos"]]
