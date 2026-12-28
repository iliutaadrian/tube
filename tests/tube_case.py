"""A Tube on an empty data folder, with a clock that the test moves. The fakes stand for YouTube."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
import tube

DAY = 86400
# In memory, on a system that has such a folder: on a disk each test waits 100 ms for SQLite's commits.
FOLDER = "/dev/shm" if os.path.isdir("/dev/shm") else None


def rounded(age):
    """An age in days as YouTube tells it: "2 hours ago" for 0.1, "3 weeks ago" from 21, "1 month ago" from 30."""
    for unit in (365, 30, 7, 1, 1 / 24):
        if age >= unit:
            return age // unit * unit
    return age


def answer(prepared):
    """What a fake says. A prepared failure is raised."""
    if isinstance(prepared, Exception):
        raise prepared
    return prepared


class TubeCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(dir=FOLDER)
        self.addCleanup(self.dir.cleanup)
        self.now = 1766966400  # 2025-12-29 00:00 UTC
        clock = mock.patch.object(tube.time, "time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.listed, self.feed = {}, {}
        self.results, self.searched = [], []
        self.about, self.asked = {}, []
        self.start()

    def start(self):
        self.app = tube.App({"data_dir": self.dir.name}, list_channel=lambda url, limit: self.listed,
                            rss=lambda channel_id: self.feed, search=self.search_youtube, describe=self.describe)

    def describe(self, vid):
        self.asked.append(vid)
        return answer(self.about[vid])

    def search_youtube(self, query, limit):
        self.searched.append(query)
        return answer(self.results)

    def follow(self, name, *ages, titles=None, in_feed=None):
        """Subscribe to a channel with an upload for each age in days, newest first. Returns their ids.
        Its list has rounded dates, its feed the exact ones for all of them, or for the first few."""
        key = name.replace(" ", "")
        vids = [f"{key[:6]:-<6}{n:05}" for n in range(len(ages))]
        titles = titles or ["Dovetail jig, part " + vid for vid in vids]
        self.listed = {"id": f"UC{key:-<22}", "name": name, "entries": [
            {"vid": vid, "title": title, "duration": 754, "published": int(self.now - rounded(age) * DAY)}
            for vid, title, age in zip(vids, titles, ages)]}
        self.feed_has(vids[:in_feed], ages)
        self.app.subscribe(self.listed["id"])
        return vids

    def feed_has(self, vids, ages):
        """The channel's feed gives the exact time of these uploads."""
        self.feed = {vid: (int(self.now - age * DAY), 900, "Plans") for vid, age in zip(vids, ages)}

    def youtube_finds(self, *vids):
        self.results = [{"vid": vid, "title": "Lighthouse, part " + vid, "channel": "Sea Stories",
                         "channel_id": "UCseaSeaSeaSeaSeaSeaSeaA", "duration": 1201, "views": 462310,
                         "published": self.now - 21 * DAY} for vid in vids]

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
