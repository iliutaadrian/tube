#!/usr/bin/env python3
"""Tube: a personal video site. Your subscriptions plus YouTube searches for your interests.

Stdlib only (http.server + sqlite3). Runs on the always-on homelab.
Config: tube.json next to this file, or the path in TUBE_CONFIG.

  data/state.db     channels, interests, their videos, and what you liked / saved / watched / searched for

  GET    /api/home                         shelves for the home page
  GET    /api/subs?channel=&offset=        newest videos from your channels
  GET    /api/channels                     your subscriptions
  POST   /api/channels {"url": ...}        subscribe (channel URL, @handle or UC... id)
  DELETE /api/channels/<id>                unsubscribe; what you played or marked stays in your lists
  GET    /api/interests                    your interests
  POST   /api/interests {"name": ...}      add an interest and search YouTube for it
  DELETE /api/interests/<id>               remove an interest
  GET    /api/foryou?interest=&offset=     the interests' search results, blended
  GET    /api/search?q=                    your channels plus a live YouTube search
  GET    /api/search?q=&in=channels&offset=  only your channels, at once
  GET    /api/searches                     your remembered searches, the 6 newest
  POST   /api/searches {"q": ...}          remember one
  DELETE /api/searches?q=                  forget one
  GET    /api/video/<vid>                  one video with related videos; asks YouTube about a video in no list
  GET    /api/list?kind=later|liked|history|unfinished
  POST   /api/state {"vid": ..., liked, later, watched, progress, duration, hidden}
  POST   /api/download {"vid": ...}        queue a download into the Plex folder (needs download_dir)
  GET    /api/download/<vid>               its status: queued, running, done or failed
  GET    /api/description/<vid>            the uploader's description, from the channel feed or fetched once
  GET    /health                           liveness, no token

Every /api route needs the app token (Authorization: Bearer <token>).
"""
import contextlib
import hmac
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".json": "application/manifest+json",
        ".png": "image/png", ".svg": "image/svg+xml"}
PAGE = 48
SHELF = 4
MORE = 6  # videos in each list of the video page
REFRESH_WINDOW = 30  # newest videos listed per channel on a routine refresh
DESCRIBE_AHEAD = 3  # newest videos per channel that yt-dlp describes when the feed did not
DAY = 86400
HOME_AGE = 14 * DAY  # Home shows only what was uploaded or played since
STARTED = 30  # seconds played before a video counts as opened
VID_RE = re.compile(r"[\w-]{11}")
CHANNEL_RE = re.compile(r"UC[\w-]{22}")
INTEREST_RESULTS = 30  # search results kept per interest
SEARCH_RESULTS = 20
OWN_RESULTS = 24        # of your own channels, in one answer
MIN_SECONDS = 90        # shorter results are Shorts or teasers
RSS_NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
          "media": "http://search.yahoo.com/mrss/"}

STATE_SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, added_at INTEGER NOT NULL,
  refreshed_at INTEGER, error TEXT
);
CREATE TABLE IF NOT EXISTS sub_videos (
  vid TEXT PRIMARY KEY,
  channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
  title TEXT NOT NULL, duration REAL, views INTEGER,
  published INTEGER,              -- upload time, or YouTube's rounded age as a time when date_approx is 1
  sort_key REAL NOT NULL,         -- upload time, or an order-preserving estimate
  date_approx INTEGER NOT NULL    -- 1 when sort_key is an estimate
);
CREATE INDEX IF NOT EXISTS sub_videos_sort ON sub_videos(sort_key DESC);
CREATE INDEX IF NOT EXISTS sub_videos_channel ON sub_videos(channel_id, sort_key DESC);
CREATE TABLE IF NOT EXISTS state (
  vid TEXT PRIMARY KEY, liked INTEGER NOT NULL DEFAULT 0, later INTEGER NOT NULL DEFAULT 0,
  hidden INTEGER NOT NULL DEFAULT 0, watched_at INTEGER, progress REAL NOT NULL DEFAULT 0,
  duration REAL, updated_at INTEGER NOT NULL,
  seen_at INTEGER                 -- when it last played or was marked as watched
);
CREATE TABLE IF NOT EXISTS interests (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, added_at INTEGER NOT NULL,
  refreshed_at INTEGER, error TEXT
);
CREATE TABLE IF NOT EXISTS found_videos (  -- videos YouTube search returned, for an interest or the search box
  vid TEXT PRIMARY KEY, title TEXT NOT NULL, channel TEXT, channel_id TEXT, duration REAL, views INTEGER,
  found_at INTEGER NOT NULL,
  published INTEGER               -- upload time, mostly YouTube's rounded age as a time
);
CREATE TABLE IF NOT EXISTS interest_videos (
  interest_id INTEGER NOT NULL REFERENCES interests(id) ON DELETE CASCADE,
  vid TEXT NOT NULL, rank INTEGER NOT NULL,  -- position in YouTube's own ordering
  PRIMARY KEY (interest_id, vid)
);
CREATE TABLE IF NOT EXISTS searches (
  q TEXT PRIMARY KEY COLLATE NOCASE, used_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS descriptions (
  vid TEXT PRIMARY KEY, text TEXT NOT NULL, upload_date TEXT, views INTEGER, fetched_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS downloads (
  vid TEXT PRIMARY KEY, title TEXT, status TEXT NOT NULL,  -- queued, running, done, failed
  error TEXT, path TEXT, queued_at INTEGER NOT NULL, finished_at INTEGER
);
"""

# What flags() reads.
STATE_COLUMNS = "s.liked, s.later, s.hidden, s.watched_at, s.progress, s.duration AS seen_duration, s.seen_at"
FOUND_SELECT = f"""SELECT v.vid, v.title, v.channel, v.channel_id, v.duration, v.views, v.published, {STATE_COLUMNS}
  FROM found_videos v LEFT JOIN state s ON s.vid = v.vid"""
SUB_SELECT = f"""SELECT v.vid, v.title, c.name AS channel, v.channel_id, v.duration, v.views, v.published,
  {STATE_COLUMNS}
  FROM sub_videos v JOIN channels c ON c.id = v.channel_id LEFT JOIN state s ON s.vid = v.vid"""
# Conditions on the state table alone.
SEEN = "(watched_at IS NOT NULL OR progress > 0)"
UNFINISHED = "place(progress, duration) > 0 AND watched_at IS NULL AND hidden = 0"
# Never opened and not taken off Home, in a query where s is the video's state row or nothing.
UNOPENED = f"s.watched_at IS NULL AND COALESCE(s.progress, 0) <= {STARTED} AND COALESCE(s.hidden, 0) = 0"
KNOWN_TITLE = "SELECT title FROM sub_videos WHERE vid = ? UNION ALL SELECT title FROM found_videos WHERE vid = ?"


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def channel_url(text):
    """Normalise what the user typed into a channel's /videos tab URL (regular uploads, no Shorts)."""
    text = (text or "").strip()
    if CHANNEL_RE.fullmatch(text):
        return f"https://www.youtube.com/channel/{text}/videos"
    if re.fullmatch(r"@[\w.-]{1,60}", text):
        return f"https://www.youtube.com/{text}/videos"
    m = re.fullmatch(rf"https?://(?:www\.|m\.)?youtube\.com/(channel/{CHANNEL_RE.pattern}"
                     r"|@[\w.%-]{1,90}|c/[\w.%-]{1,90}|user/[\w.%-]{1,90})(?:[/?#].*)?", text)
    if m:
        return f"https://www.youtube.com/{m.group(1)}/videos"
    raise HttpError(400, "That is not the address or @name of a channel")


# Many videos in one request. YouTube tells their age rounded ("3 weeks ago"), yt-dlp turns that into a timestamp.
FLAT_LIST = ["--flat-playlist", "--no-warnings", "-J", "--extractor-args", "youtubetab:approximate_date"]


def run_ytdlp(cmd, timeout):
    """The output of a yt-dlp command. A failure is raised with YouTube's own reason, short enough to show."""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"YouTube did not answer in {timeout} seconds") from None
    text = out.stdout.strip()
    if out.returncode != 0 or not text:
        said = out.stderr.strip()
        _, told, reason = said.rpartition("ERROR:")
        reason = reason.partition("\n")[0]
        # Both can quote the cookie file. YouTube's own "confirm you're not a bot" speaks of cookies too, and is shown.
        if "cookies file" in reason or not told and "cookie" in said.lower():
            raise RuntimeError("yt-dlp failed. Its message is about cookies, so it is not shown here")
        if not told:
            # A crash: a traceback, with the reason in its last line.
            last = said.rpartition("\n")[2]
            reason = "" if "WARNING:" in last else last
        # "[youtube] dQw4w9WgXcQ: Private video", or with the id of a channel instead of a video
        reason = re.sub(rf"^\[[^\]]+\] (({VID_RE.pattern}|{CHANNEL_RE.pattern}): )?", "", reason.strip())
        raise RuntimeError(reason[:300] or "yt-dlp failed")
    return text


def ytdlp_list(ytdlp, url, limit=None):
    """List a channel's uploads, newest first: {"id", "name", "entries": [{vid, title, duration, published}]}."""
    cmd = [*ytdlp, *FLAT_LIST]
    if limit:
        cmd += ["--playlist-end", str(limit)]
    data = json.loads(run_ytdlp(cmd + ["--", url], timeout=600))
    entries = [{"vid": e["id"], "title": e.get("title") or "", "duration": e.get("duration"),
                "published": e.get("timestamp")}
               for e in data.get("entries") or [] if e and VID_RE.fullmatch(e.get("id") or "")]
    return {"id": data.get("channel_id"), "name": data.get("channel") or data.get("uploader"), "entries": entries}


def ytdlp_search(ytdlp, query, limit):
    """YouTube's own search results for a phrase, in its order, without Shorts and live streams."""
    out = run_ytdlp([*ytdlp, *FLAT_LIST, "--", f"ytsearch{int(limit)}:{query}"], timeout=30)
    found = []
    for e in json.loads(out).get("entries") or []:
        if not e or not VID_RE.fullmatch(e.get("id") or "") or "/shorts/" in (e.get("url") or ""):
            continue
        if not isinstance(e.get("duration"), (int, float)) or e["duration"] < MIN_SECONDS:
            continue
        views = e.get("view_count")
        found.append({"vid": e["id"], "title": e.get("title") or "", "channel": e.get("channel") or e.get("uploader"),
                      "channel_id": e.get("channel_id"), "duration": e["duration"],
                      "views": views if isinstance(views, int) else None, "published": e.get("timestamp")})
    return found


def ytdlp_download(ytdlp, vid, dest, tmp, height=720):
    """Download one video the way the Pinchflat "plex" profile does: H.264/AAC mp4 at up to `height`,
    metadata and cover embedded, a -thumb.jpg beside it. Returns the final file path."""
    name = "%(channel)s %(title)s"
    cmd = [*ytdlp, "--no-playlist", "--no-warnings", "--no-progress",
           "-S", f"res:{int(height)},vcodec:h264,acodec:m4a", "--remux-video", "mp4",
           "--embed-metadata", "--embed-thumbnail", "--write-thumbnail", "--convert-thumbnails", "jpg",
           "-P", dest, "-P", "temp:" + tmp,  # partial files stay out of the Plex folder
           "-o", name + ".%(ext)s", "-o", "thumbnail:" + name + "-thumb.%(ext)s",
           "--print", "after_move:filepath", "--", f"https://www.youtube.com/watch?v={vid}"]
    return run_ytdlp(cmd, timeout=3 * 3600).splitlines()[-1]


def ytdlp_describe(ytdlp, vid):
    """What the video's own page says: the uploader's description, upload_date (YYYYMMDD) and more. No download."""
    # Nothing is played here, so yt-dlp need not unlock the video formats: that is most of its work.
    out = run_ytdlp([*ytdlp, "--skip-download", "--no-playlist", "--no-warnings",
                     "--no-js-runtimes", "--extractor-args", "youtube:skip=hls,dash",
                     "--print",
                     "%(.{title,channel,channel_id,duration,description,upload_date,timestamp,view_count})j",
                     "--", f"https://www.youtube.com/watch?v={vid}"], timeout=120)
    return json.loads(out.splitlines()[-1])


def fetch_rss(channel_id):
    """Exact upload time, views and description of a channel's ~15 newest uploads: {vid: (ts, views, text)}."""
    req = urllib.request.Request(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        root = ET.fromstring(resp.read(2_000_000))
    out = {}
    for entry in root.findall("a:entry", RSS_NS):
        vid = entry.findtext("yt:videoId", namespaces=RSS_NS)
        published = entry.findtext("a:published", namespaces=RSS_NS)
        if not vid or not published:
            continue
        stats = entry.find("media:group/media:community/media:statistics", RSS_NS)
        views = int(stats.get("views")) if stats is not None and (stats.get("views") or "").isdigit() else None
        text = entry.findtext("media:group/media:description", "", RSS_NS)
        out[vid] = (int(datetime.fromisoformat(published).timestamp()), views, text)
    return out


def finished(progress, duration):
    """True when only the end is left: the last 3 minutes, or the last fifth of a short video."""
    return bool(duration) and duration - progress <= min(180, duration / 5)


def place(progress, duration):
    """Seconds to go on from, 0 when the video was hardly started or stopped at its end. Also an SQLite function."""
    return progress if progress > STARTED and not finished(progress, duration) else 0


def clean(text):
    """What the user typed: single spaces, 100 characters at most. Empty for anything but text."""
    return " ".join(text.split())[:100].rstrip() if isinstance(text, str) else ""


def fold(text):
    """The words of a text as the search compares them: small letters, no accents or apostrophes, one space before
    each. Also an SQLite function."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text)
                    if c not in "'\u2019" and not unicodedata.combining(c))
    return " " + " ".join(re.findall(r"\w+", plain.lower()))


def flags(row):
    progress, duration = row["progress"] or 0, row["seen_duration"]
    return {"liked": bool(row["liked"]), "later": bool(row["later"]), "hidden": bool(row["hidden"]),
            "watched": row["watched_at"] is not None or finished(progress, duration),
            "place": place(progress, duration), "progress": progress, "seen_duration": duration,
            "seen_at": row["seen_at"]}


def found_card(row):
    return {"vid": row["vid"], "source": "yt", "title": row["title"], "channel": row["channel"],
            "channel_id": None, "duration": row["duration"], "views": row["views"],
            "published": row["published"], **flags(row)}


def sub_card(row):
    return {"vid": row["vid"], "source": "sub", "title": row["title"], "channel": row["channel"],
            "channel_id": row["channel_id"], "duration": row["duration"], "views": row["views"],
            "published": row["published"], **flags(row)}


class App:
    def __init__(self, cfg, list_channel=None, rss=None, download=None, describe=None, search=None):
        self.cfg = cfg
        # The yt-dlp command every call starts with. A signed-in cookie file gets past YouTube's
        # "confirm you're not a bot" wall; yt-dlp writes refreshed cookies back to it.
        ytdlp = [cfg.get("ytdlp", "yt-dlp")] + (["--cookies", cfg["cookies"]] if cfg.get("cookies") else [])
        self.state_path = os.path.join(cfg["data_dir"], "state.db")
        self.list_channel = list_channel or (lambda url, limit: ytdlp_list(ytdlp, url, limit))
        self.rss = rss or fetch_rss
        self.refresh_lock = threading.Lock()
        self.download_dir = cfg.get("download_dir")
        self.download = download or (lambda vid: ytdlp_download(
            ytdlp, vid, self.download_dir,
            os.path.join(cfg["data_dir"], "download-tmp"), cfg.get("download_height", 720)))
        self.download_wake = threading.Event()
        self.describe = describe or (lambda vid: ytdlp_describe(ytdlp, vid))
        self.search_youtube = search or (lambda query, limit: ytdlp_search(ytdlp, query, limit))
        with self.connect() as con:
            con.executescript(STATE_SCHEMA)
            for table, column in (("state", "seen_at"), ("found_videos", "published")):
                if column not in [r["name"] for r in con.execute(f"PRAGMA table_info({table})")]:
                    con.execute(f"ALTER TABLE {table} ADD COLUMN {column} INTEGER")
            # Rows from before the column, or from an older server that ran again after a rollback.
            con.execute(f"UPDATE state SET seen_at = updated_at WHERE seen_at IS NULL AND {SEEN}")

    @contextlib.contextmanager
    def connect(self):
        """One connection per request."""
        con = sqlite3.connect("file:" + urllib.parse.quote(self.state_path), uri=True, timeout=30)
        try:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA journal_mode = WAL")
            con.execute("PRAGMA foreign_keys = ON")
            con.create_function("place", 2, place)
            con.create_function("fold", 1, fold)
            with con:
                yield con
        finally:
            con.close()

    # ---- subscriptions ----

    def subscribe(self, text):
        url = channel_url(text)
        try:
            listing = self.list_channel(url, None)
        except Exception as e:
            raise HttpError(502, f"Could not read that channel: {e}")
        if not listing.get("id") or not listing.get("name"):
            raise HttpError(502, "That page did not look like a channel")
        with self.connect() as con:
            con.execute("INSERT INTO channels (id, name, added_at) VALUES (?,?,?) "
                        "ON CONFLICT(id) DO UPDATE SET name = excluded.name",
                        (listing["id"], listing["name"], int(time.time())))
        self.store_listing(listing)
        return {"id": listing["id"], "name": listing["name"], "videos": len(listing["entries"])}

    def refresh_channel(self, channel_id, full=False):
        url = f"https://www.youtube.com/channel/{channel_id}/videos"
        try:
            listing = self.list_channel(url, None if full else REFRESH_WINDOW)
            listing["id"] = channel_id
            self.store_listing(listing)
            for entry in listing["entries"][:DESCRIBE_AHEAD]:
                try:
                    self.description(entry["vid"], ahead=True)
                except HttpError as e:  # says nothing about the channel, and the next refresh asks again
                    print(f"video {entry['vid']}: {e}", file=sys.stderr, flush=True)
            error = None
        except Exception as e:
            error = str(e)
        with self.connect() as con:
            con.execute("UPDATE channels SET refreshed_at = ?, error = ? WHERE id = ?",
                        (int(time.time()), error, channel_id))
        return error

    def store_listing(self, listing):
        """Upsert a newest-first listing. The feed gives exact dates and descriptions for recent uploads;
        older ones keep their first rounded date, and are sorted by an estimate that keeps the channel's own order."""
        channel_id = listing["id"]
        try:
            feed = self.rss(channel_id)
        except Exception as e:  # YouTube's feed service can be down for hours
            print(f"feed {channel_id} failed: {e}", file=sys.stderr, flush=True)
            feed = {}
        with self.connect() as con:
            if not con.execute("SELECT 1 FROM channels WHERE id = ?", (channel_id,)).fetchone():
                return
            for vid, (published, _, _) in feed.items():  # before the rows are read, it moves them
                self.store_upload_time(con, vid, published)
            existing = {r["vid"]: r for r in con.execute(
                "SELECT vid, sort_key, date_approx, published, views FROM sub_videos WHERE channel_id = ?",
                (channel_id,))}
            last_key = time.time()
            for e in listing["entries"]:
                old = existing.get(e["vid"])
                published, views = old["published"] if old else None, old["views"] if old else None
                if e["vid"] in feed:
                    published, views, text = feed[e["vid"]]
                    sort_key, approx = float(published), 0
                    if text:  # never let an empty feed text erase a stored description
                        day = time.strftime("%Y%m%d", time.gmtime(published))
                        self.store_description(con, e["vid"], text, day, views)
                elif old:
                    sort_key, approx = old["sort_key"], old["date_approx"]
                else:
                    sort_key, approx = min(e["published"] or last_key - DAY, last_key - 1), 1
                    next_key = max((r["sort_key"] for r in existing.values() if r["sort_key"] < last_key), default=0)
                    if sort_key <= next_key:  # listed above that one, whatever its rounded date says
                        sort_key = (next_key + last_key) / 2
                last_key = sort_key
                con.execute(
                    "INSERT INTO sub_videos (vid, channel_id, title, duration, views, published, sort_key, date_approx) "
                    "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(vid) DO UPDATE SET title = excluded.title, "
                    "duration = COALESCE(excluded.duration, duration), views = excluded.views, "
                    "published = excluded.published, sort_key = excluded.sort_key, date_approx = excluded.date_approx",
                    (e["vid"], channel_id, e["title"], e["duration"], views, published or e["published"], sort_key,
                     approx))

    def store_upload_time(self, con, vid, exact):
        """An estimated upload time becomes exact. The channel's older estimates move back until they are below it."""
        old = con.execute("SELECT channel_id, sort_key FROM sub_videos WHERE vid = ? AND date_approx = 1",
                          (vid,)).fetchone()
        if not old:
            return
        older = "WHERE channel_id = ? AND date_approx = 1 AND sort_key < ?"
        newest = con.execute(f"SELECT MAX(sort_key) FROM sub_videos {older}", tuple(old)).fetchone()[0]
        if newest and newest >= exact:
            con.execute(f"UPDATE sub_videos SET sort_key = sort_key - ? {older}", (newest - exact + 1, *old))
        con.execute("UPDATE sub_videos SET published = ?, sort_key = ?, date_approx = 0 WHERE vid = ?",
                    (exact, exact, vid))

    def refresh_all(self):
        if not self.refresh_lock.acquire(blocking=False):
            return
        try:
            with self.connect() as con:
                rows = con.execute("SELECT c.id, (SELECT COUNT(*) FROM sub_videos v WHERE v.channel_id = c.id) AS n "
                                   "FROM channels c").fetchall()
            for row in rows:
                self.refresh_channel(row["id"], full=row["n"] == 0)
        finally:
            self.refresh_lock.release()

    def seed(self, path):
        """First start: subscribe to the channels in channels.seed.json (ids only, filled by the refresher)."""
        if not os.path.exists(path):
            return
        with open(path, encoding="utf-8") as f:
            seeds = json.load(f)
        with self.connect() as con:
            if con.execute("SELECT 1 FROM channels LIMIT 1").fetchone():
                return
            con.executemany("INSERT INTO channels (id, name, added_at) VALUES (?,?,?)",
                            [(c["id"], c["name"], int(time.time())) for c in seeds])

    def refresher(self):
        while True:
            for job in (self.refresh_all, self.refresh_interests):
                try:
                    job()
                except Exception as e:
                    print(f"refresh failed: {e}", file=sys.stderr, flush=True)
            time.sleep(max(5, int(self.cfg.get("refresh_minutes", 60))) * 60)

    # ---- interests ----

    def store_found(self, con, entries):
        con.executemany(
            # The first date stays: YouTube rounds an age more, the older the video gets.
            "INSERT INTO found_videos (vid, title, channel, channel_id, duration, views, published, found_at) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(vid) DO UPDATE SET title = excluded.title, "
            "channel = COALESCE(channel, excluded.channel), channel_id = COALESCE(channel_id, excluded.channel_id), "
            "views = COALESCE(excluded.views, views), published = COALESCE(published, excluded.published)",
            [(e["vid"], e["title"], e["channel"], e["channel_id"], e["duration"], e["views"], e["published"],
              int(time.time())) for e in entries])

    def refresh_interest(self, interest_id):
        """Search YouTube for the interest and replace its results. Old results survive a failed search."""
        with self.connect() as con:
            row = con.execute("SELECT name FROM interests WHERE id = ?", (interest_id,)).fetchone()
        if not row:
            return None
        try:
            entries, error = self.search_youtube(row["name"], INTEREST_RESULTS), None
        except Exception as e:
            entries, error = None, str(e) or "Search failed"
        with self.connect() as con:
            if entries is not None:
                self.store_found(con, entries)
                con.execute("DELETE FROM interest_videos WHERE interest_id = ?", (interest_id,))
                con.executemany("INSERT OR IGNORE INTO interest_videos (interest_id, vid, rank) VALUES (?,?,?)",
                                [(interest_id, e["vid"], i) for i, e in enumerate(entries)])
            con.execute("UPDATE interests SET refreshed_at = ?, error = ? WHERE id = ?",
                        (int(time.time()), error, interest_id))
        return error

    def refresh_interests(self):
        stale = time.time() - float(self.cfg.get("interest_refresh_hours", 24)) * 3600
        with self.connect() as con:
            ids = [r["id"] for r in con.execute(
                "SELECT id FROM interests WHERE refreshed_at IS NULL OR refreshed_at < ?", (stale,))]
        for interest_id in ids:
            self.refresh_interest(interest_id)

    def add_interest(self, name):
        name = clean(name)
        if not 2 <= len(name) <= 60:
            raise HttpError(400, "Name the interest in 2 to 60 characters")
        with self.connect() as con:
            if con.execute("SELECT 1 FROM interests WHERE name = ?", (name,)).fetchone():
                raise HttpError(400, "You already have that interest")
            interest_id = con.execute("INSERT INTO interests (name, added_at) VALUES (?, ?)",
                                      (name, int(time.time()))).lastrowid
        error = self.refresh_interest(interest_id)
        return {"id": interest_id, "name": name, "error": error}

    def remove_interest(self, interest_id):
        with self.connect() as con:
            if con.execute("DELETE FROM interests WHERE id = ?", (interest_id,)).rowcount == 0:
                raise HttpError(404, "Unknown interest")
        return {"ok": True}

    def interests(self):
        with self.connect() as con:
            return {"interests": [dict(r) for r in con.execute(
                "SELECT i.id, i.name, i.refreshed_at, i.error, COUNT(v.vid) AS videos "
                "FROM interests i LEFT JOIN interest_videos v ON v.interest_id = i.id GROUP BY i.id "
                "ORDER BY i.name COLLATE NOCASE")]}

    def for_you_vids(self, con, interest=None):
        """Unopened results of every interest, taken in turns: each interest's 1st, then each one's 2nd..."""
        where, args = "", []
        if interest:
            where, args = " AND iv.interest_id = ?", [interest]
        return list(dict.fromkeys(r["vid"] for r in con.execute(
            "SELECT iv.vid FROM interest_videos iv LEFT JOIN state s ON s.vid = iv.vid "
            f"WHERE {UNOPENED}{where} ORDER BY iv.rank, iv.interest_id", args)))

    def for_you(self, q):
        offset = int_arg(q, "offset")
        with self.connect() as con:
            vids = self.for_you_vids(con, q.get("interest"))
            return page(self.cards(con, vids[offset:offset + PAGE]), offset, more=len(vids) > offset + PAGE)

    # ---- downloads to the Plex folder ----

    def download_status(self, con, vid):
        out = {"enabled": bool(self.download_dir), "status": None, "error": None}
        row = con.execute("SELECT status, error, path FROM downloads WHERE vid = ?", (vid,)).fetchone()
        if row and not (row["status"] == "done" and not os.path.exists(row["path"] or "")):
            out.update(status=row["status"], error=row["error"])  # a file deleted from Plex can be fetched again
        if out["status"] == "queued":  # one download at a time: say how many are in front
            out["ahead"] = con.execute(
                "SELECT COUNT(*) FROM downloads WHERE status = 'running' OR (status = 'queued' AND queued_at < "
                "(SELECT queued_at FROM downloads WHERE vid = ?))", (vid,)).fetchone()[0]
        return out

    def downloaded_file(self, vid):
        """Path of a finished download, for "Save to device". None unless it is a file in the download folder."""
        if not self.download_dir or not VID_RE.fullmatch(vid or ""):
            return None
        with self.connect() as con:
            row = con.execute("SELECT path FROM downloads WHERE vid = ? AND status = 'done'", (vid,)).fetchone()
        full = os.path.realpath(row["path"]) if row and row["path"] else ""
        inside = full.startswith(os.path.realpath(self.download_dir) + os.sep)
        return full if inside and os.path.isfile(full) else None

    def queue_download(self, body):
        vid = body.get("vid")
        if not self.download_dir:
            raise HttpError(400, "Downloads are not set up: add download_dir to tube.json")
        if not isinstance(vid, str) or not VID_RE.fullmatch(vid):
            raise HttpError(400, "vid required")
        with self.connect() as con:
            known = con.execute(KNOWN_TITLE, (vid, vid)).fetchone()
            if not known:
                raise HttpError(404, "Unknown video")
            if self.download_status(con, vid)["status"] not in ("queued", "running", "done"):
                con.execute("INSERT INTO downloads (vid, title, status, queued_at) VALUES (?,?,'queued',?) "
                            "ON CONFLICT(vid) DO UPDATE SET status = 'queued', error = NULL, path = NULL, "
                            "queued_at = excluded.queued_at, finished_at = NULL", (vid, known["title"], int(time.time())))
            out = self.download_status(con, vid)
        self.download_wake.set()
        return out

    def run_next_download(self):
        """Download the oldest queued video. One at a time: the homelab is an old machine. False when idle."""
        with self.connect() as con:
            row = con.execute("SELECT vid FROM downloads WHERE status = 'queued' ORDER BY queued_at LIMIT 1").fetchone()
            if not row:
                return False
            con.execute("UPDATE downloads SET status = 'running' WHERE vid = ?", (row["vid"],))
        path = error = None
        try:
            free_gb = shutil.disk_usage(self.download_dir).free / 1e9
            if free_gb < float(self.cfg.get("download_min_free_gb", 10)):
                raise RuntimeError(f"Only {free_gb:.0f} GB free on the homelab, download skipped")
            path = self.download(row["vid"])
        except Exception as e:
            error = str(e) or "Download failed"
            print(f"download {row['vid']} failed: {error}", file=sys.stderr, flush=True)
        with self.connect() as con:
            con.execute("UPDATE downloads SET status = ?, error = ?, path = ?, finished_at = ? WHERE vid = ?",
                        ("failed" if error else "done", error, path, int(time.time()), row["vid"]))
        return True

    def downloader(self):
        with self.connect() as con:  # a restart interrupts the running download: start it again
            con.execute("UPDATE downloads SET status = 'queued' WHERE status = 'running'")
        while True:
            try:
                while self.run_next_download():
                    pass
            except Exception as e:
                print(f"downloader failed: {e}", file=sys.stderr, flush=True)
            self.download_wake.wait(300)
            self.download_wake.clear()

    # ---- reads ----

    def cards(self, con, vids):
        """Cards for mixed vids, in the given order. A subscribed video wins over its search twin."""
        vids = list(dict.fromkeys(vids))
        if not vids:
            return []
        marks = ",".join("?" * len(vids))
        found = {r["vid"]: found_card(r) for r in con.execute(f"{FOUND_SELECT} WHERE v.vid IN ({marks})", vids)}
        found.update({r["vid"]: sub_card(r) for r in con.execute(f"{SUB_SELECT} WHERE v.vid IN ({marks})", vids)})
        return [found[v] for v in vids if v in found]

    def home(self):
        shelves, since = [], time.time() - HOME_AGE

        def add(key, title, videos, link):
            if videos:
                shelves.append({"id": key, "title": title, "link": link, "videos": videos})

        with self.connect() as con:
            started = self.cards(con, [r["vid"] for r in con.execute(
                f"SELECT vid FROM state WHERE {UNFINISHED} AND seen_at > ? ORDER BY seen_at DESC", (since,))])[:SHELF]
            add("continue", "Continue watching", started, "#/history/unfinished")
            add("subs", "New from your channels", self.cards(con, [r["vid"] for r in con.execute(
                "SELECT vid FROM (SELECT v.vid, v.sort_key, "
                "ROW_NUMBER() OVER (PARTITION BY v.channel_id ORDER BY v.sort_key DESC) AS nth "
                "FROM sub_videos v LEFT JOIN state s ON s.vid = v.vid "
                f"WHERE v.date_approx = 0 AND v.sort_key > ? AND {UNOPENED}) "
                "WHERE nth <= 2 ORDER BY sort_key DESC LIMIT ?", (since, 2 * SHELF))]), "#/subs")
            saved = self.cards(con, [r["vid"] for r in con.execute(
                "SELECT vid FROM state WHERE later = 1 AND hidden = 0 ORDER BY updated_at DESC")])
            add("later", "Watch later", [card for card in saved if card not in started][:SHELF], "#/later")
            add("foryou", "For you", self.cards(con, self.for_you_vids(con)[:SHELF]), "#/foryou")
        return {"shelves": shelves}

    def subs(self, q):
        offset, channel = int_arg(q, "offset"), q.get("channel")
        with self.connect() as con:
            if channel:
                rows = con.execute(f"{SUB_SELECT} WHERE v.channel_id = ? ORDER BY v.sort_key DESC LIMIT ? OFFSET ?",
                                   (channel, PAGE + 1, offset)).fetchall()
            else:
                rows = con.execute(f"{SUB_SELECT} WHERE v.date_approx = 0 ORDER BY v.sort_key DESC LIMIT ? OFFSET ?",
                                   (PAGE + 1, offset)).fetchall()
        return page([sub_card(r) for r in rows], offset)

    def channels(self):
        with self.connect() as con:
            return {"channels": [dict(r) for r in con.execute(
                "SELECT c.id, c.name, c.refreshed_at, c.error, COUNT(v.vid) AS videos "
                "FROM channels c LEFT JOIN sub_videos v ON v.channel_id = c.id GROUP BY c.id "
                "ORDER BY c.name COLLATE NOCASE")]}

    def search(self, q):
        """Your channels, and a live YouTube search unless in=channels. The results are kept so they can be played."""
        text = clean(q.get("q"))
        entries, error = [], None
        if text and q.get("in") != "channels":
            try:
                entries = self.search_youtube(text, SEARCH_RESULTS)
            except Exception as e:
                error = str(e) or "Search failed"
        with self.connect() as con:
            self.store_found(con, entries)
            subs, following = self.search_channels(con, text, int_arg(q, "offset"))
            return {"subs": subs, "next": following, "youtube": self.cards(con, [e["vid"] for e in entries]),
                    "error": error}

    def search_channels(self, con, text, offset):
        """Every typed word begins a word of the title or of the channel's name. With the offset of the older ones."""
        words = fold(text).split()
        if not words:
            return [], None
        every = " AND ".join(["instr(fold(v.title || ' ' || c.name), ?) > 0"] * len(words))
        # By the date on the card: an estimated sort_key is only good within its channel.
        rows = con.execute(
            f"{SUB_SELECT} WHERE {every} ORDER BY COALESCE(v.published, v.sort_key) DESC, v.sort_key DESC LIMIT ? OFFSET ?",
            [*(" " + word for word in words), OWN_RESULTS + 1, offset]).fetchall()
        return [sub_card(r) for r in rows[:OWN_RESULTS]], offset + OWN_RESULTS if len(rows) > OWN_RESULTS else None

    def searches(self):
        with self.connect() as con:
            return {"searches": [r["q"] for r in con.execute(
                "SELECT q FROM searches ORDER BY used_at DESC LIMIT 6")]}

    def video(self, vid):
        with self.connect() as con:
            known = con.execute(KNOWN_TITLE, (vid, vid)).fetchone()
        if not known:
            self.look_up(vid)
        with self.connect() as con:
            more = con.execute(  # same channel: the next upload after this one, then the newest
                f"{SUB_SELECT} JOIN sub_videos this ON this.channel_id = v.channel_id "
                f"WHERE this.vid = ? AND v.vid != this.vid AND {UNOPENED} "
                "ORDER BY v.vid = (SELECT vid FROM sub_videos WHERE channel_id = this.channel_id "
                "AND sort_key > this.sort_key ORDER BY sort_key LIMIT 1) DESC, v.sort_key DESC LIMIT ?", (vid, MORE))
            related = con.execute(  # same interest
                "SELECT b.vid FROM interest_videos a JOIN interest_videos b ON b.interest_id = a.interest_id "
                f"LEFT JOIN state s ON s.vid = b.vid WHERE a.vid = ? AND b.vid != a.vid AND {UNOPENED} "
                "GROUP BY b.vid ORDER BY MIN(b.rank) LIMIT ?", (vid, MORE))
            return {"video": self.cards(con, [vid])[0], "more": [sub_card(r) for r in more],
                    "related": self.cards(con, [r["vid"] for r in related]),
                    "download": self.download_status(con, vid)}

    def look_up(self, vid):
        """Ask YouTube about a video that was in no list, and keep it like a search result."""
        if not VID_RE.fullmatch(vid):
            raise HttpError(404, "Unknown video")
        try:
            info = self.describe(vid)
        except Exception as e:
            raise HttpError(404, f"Could not open that video: {e}")
        with self.connect() as con:
            self.store_found(con, [{"vid": vid, "title": info.get("title") or "", "channel": info.get("channel"),
                                    "channel_id": info.get("channel_id"), "duration": info.get("duration"),
                                    "views": info.get("view_count"), "published": info.get("timestamp")}])
            self.store_description(con, vid, info.get("description"), info.get("upload_date"), info.get("view_count"))

    def store_description(self, con, vid, text, upload_date, views):
        con.execute("INSERT OR REPLACE INTO descriptions VALUES (?,?,?,?,?)",
                    (vid, str(text or "")[:20000], upload_date, views if isinstance(views, int) else None,
                     int(time.time())))

    def description(self, vid, ahead=False):
        """Served from state.db. The hourly refresh stores new uploads; the rest come from YouTube on first view.
        Ahead, YouTube is also asked when only the exact upload time is missing."""
        sql = "SELECT text, upload_date, views FROM descriptions WHERE vid = ?"
        with self.connect() as con:
            row = con.execute(sql, (vid,)).fetchone()
            if not row and not con.execute(KNOWN_TITLE, (vid, vid)).fetchone():
                raise HttpError(404, "Unknown video")
            estimate = ahead and con.execute(
                "SELECT 1 FROM sub_videos WHERE vid = ? AND date_approx = 1", (vid,)).fetchone()
        if not row or estimate:
            try:
                info = self.describe(vid)
            except Exception as e:
                raise HttpError(502, f"Could not read the description: {e}")
            with self.connect() as con:
                if not row:
                    views = None if ahead else info.get("view_count")  # fetched ahead, it is outdated by the first view
                    self.store_description(con, vid, info.get("description"), info.get("upload_date"), views)
                    row = con.execute(sql, (vid,)).fetchone()
                if ahead and info.get("timestamp"):
                    self.store_upload_time(con, vid, info["timestamp"])
        return {"text": row["text"], "upload_date": row["upload_date"], "views": row["views"]}

    def listing(self, q):
        kind, offset = q.get("kind"), int_arg(q, "offset")
        where, order = {"later": ("later = 1", "updated_at"), "liked": ("liked = 1", "updated_at"),
                        "history": (SEEN, "seen_at"), "unfinished": (UNFINISHED, "seen_at")}.get(kind, (None, None))
        if not where:
            raise HttpError(400, "kind must be later, liked, history or unfinished")
        with self.connect() as con:
            vids = [r["vid"] for r in con.execute(
                f"SELECT vid FROM state WHERE {where} ORDER BY {order} DESC LIMIT ? OFFSET ?", (PAGE + 1, offset))]
            return page(self.cards(con, vids[:PAGE]), offset, more=len(vids) > PAGE)

    # ---- writes ----

    def set_state(self, body):
        """Store what changed. Progress makes it a report of the player, "watched" alone is a mark made by hand."""
        vid = body.get("vid")
        if not isinstance(vid, str) or not VID_RE.fullmatch(vid):
            raise HttpError(400, "vid required")
        now = int(time.time())
        new = {"updated_at": now}
        for key in ("liked", "later", "hidden"):
            if key in body:
                new[key] = 1 if body[key] else 0
        for key in ("progress", "duration"):
            if isinstance(body.get(key), (int, float)) and body[key] >= 0:
                new[key] = float(body[key])
        reported = "progress" in new
        if reported or body.get("watched"):
            new["seen_at"] = now
        sql = f"SELECT {STATE_COLUMNS} FROM state s WHERE s.vid = ?"
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO state (vid, updated_at) VALUES (?, ?)", (vid, now))
            old = con.execute(sql, (vid,)).fetchone()
            if "watched" in body:
                new["watched_at"] = now if body["watched"] else None
                if not reported:
                    new["progress"] = 0
                    if body["watched"]:
                        new.setdefault("later", 0)
            elif reported and finished(old["progress"], old["seen_duration"]):
                # Playing again overwrites the end it was seen to, and a row from an older server has no mark yet.
                new["watched_at"] = old["watched_at"] or old["seen_at"]
            elif reported and finished(new["progress"], new.get("duration", old["seen_duration"])):
                new["watched_at"] = now
                new.setdefault("later", 0)
            sets = ", ".join(f"{key} = ?" for key in new)
            con.execute(f"UPDATE state SET {sets} WHERE vid = ?", (*new.values(), vid))
            return {"vid": vid, **flags(con.execute(sql, (vid,)).fetchone())}

    def set_search(self, text, remembered):
        """Remember the words, in the newest spelling, or forget them."""
        words = clean(text)
        if not words:
            raise HttpError(400, "q required")
        with self.connect() as con:
            con.execute("DELETE FROM searches WHERE q = ?", (words,))
            if remembered:
                con.execute("INSERT INTO searches (q, used_at) VALUES (?,?)", (words, int(time.time())))
        return self.searches()

    def unsubscribe(self, channel_id):
        """The channel's videos go with it, except the ones you played or marked: they stay like search results."""
        with self.connect() as con:
            self.store_found(con, con.execute(
                f"{SUB_SELECT} WHERE v.channel_id = ? AND s.vid IS NOT NULL", (channel_id,)).fetchall())
            if con.execute("DELETE FROM channels WHERE id = ?", (channel_id,)).rowcount == 0:
                raise HttpError(404, "Unknown channel")
        return {"ok": True}

    # ---- routing ----

    def authorised(self, token):
        expected = self.cfg.get("token") or ""
        return bool(expected) and hmac.compare_digest((token or "").encode(), expected.encode())

    def api(self, method, path, q, body, token):
        """Returns (status, json-able). Raises nothing: errors become {"error": ...}."""
        try:
            if not self.authorised(token):
                raise HttpError(401, "Token required")
            parts = [p for p in path.split("/") if p][1:]
            route = (method, parts[0] if parts else "", len(parts))
            if route == ("GET", "home", 1):
                return 200, self.home()
            if route == ("GET", "subs", 1):
                return 200, self.subs(q)
            if route == ("GET", "channels", 1):
                return 200, self.channels()
            if route == ("POST", "channels", 1):
                return 200, self.subscribe(body.get("url"))
            if route == ("DELETE", "channels", 2):
                return 200, self.unsubscribe(parts[1])
            if route == ("GET", "interests", 1):
                return 200, self.interests()
            if route == ("POST", "interests", 1):
                return 200, self.add_interest(body.get("name"))
            if route == ("DELETE", "interests", 2):
                return 200, self.remove_interest(parts[1])
            if route == ("GET", "foryou", 1):
                return 200, self.for_you(q)
            if route == ("GET", "search", 1):
                return 200, self.search(q)
            if route == ("GET", "searches", 1):
                return 200, self.searches()
            if route == ("POST", "searches", 1):
                return 200, self.set_search(body.get("q"), remembered=True)
            if route == ("DELETE", "searches", 1):
                return 200, self.set_search(q.get("q"), remembered=False)
            if route == ("GET", "video", 2):
                return 200, self.video(parts[1])
            if route == ("GET", "list", 1):
                return 200, self.listing(q)
            if route == ("POST", "state", 1):
                return 200, self.set_state(body)
            if route == ("GET", "description", 2):
                return 200, self.description(parts[1])
            if route == ("POST", "download", 1):
                return 200, self.queue_download(body)
            if route == ("GET", "download", 2):
                with self.connect() as con:
                    return 200, self.download_status(con, parts[1])
            raise HttpError(404, "Not found")
        except HttpError as e:
            return e.status, {"error": str(e)}


def int_arg(q, key):
    try:
        return max(0, int(q.get(key) or 0))
    except ValueError:
        return 0


def page(cards, offset, more=None):
    if more is None:
        more, cards = len(cards) > PAGE, cards[:PAGE]
    return {"videos": cards, "next": offset + PAGE if more else None}


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "tube"

        def log_message(self, *args):
            pass

        def send(self, status, body, ctype, cache="no-store"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.end_headers()
            self.wfile.write(body)

        def send_download(self, full):
            """A downloaded video as an attachment, whole or the byte range asked for (a paused save resumes)."""
            size = os.path.getsize(full)
            start, end, status = 0, size - 1, 200
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), end) if m.group(2) else end
                else:
                    start = max(0, size - int(m.group(2)))
                status = 206
            self.send_response(416 if start > end else status)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if start > end:
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            name = os.path.basename(full)
            plain = re.sub(r'[^A-Za-z0-9 ._()-]', "_", name)
            self.send_header("Content-Type", "video/mp4" if name.lower().endswith(".mp4") else "application/octet-stream")
            self.send_header("Content-Disposition",
                             f"attachment; filename=\"{plain}\"; filename*=UTF-8''{urllib.parse.quote(name)}")
            self.send_header("Content-Length", str(end - start + 1))
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with open(full, "rb") as f:
                f.seek(start)
                left = end - start + 1
                try:
                    while left > 0:
                        chunk = f.read(min(262144, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the browser cancelled the save

        def dispatch(self, method):
            url = urllib.parse.urlsplit(self.path)
            if url.path == "/health":
                return self.send(200, b'{"ok":true}', "application/json")
            if url.path.startswith("/file/"):
                # A plain link cannot send headers, so the token may come in the query string here.
                token = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip() \
                    or urllib.parse.parse_qs(url.query).get("token", [""])[0]
                if method != "GET" or not app.authorised(token):
                    return self.send(401, b"Token required", "text/plain")
                full = app.downloaded_file(url.path.split("/", 2)[2])
                return self.send_download(full) if full else self.send(404, b"Not found", "text/plain")
            if url.path.startswith("/api/"):
                body = {}
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    try:
                        body = json.loads(self.rfile.read(min(length, 65536)))
                    except ValueError:
                        body = None
                    if not isinstance(body, dict):
                        return self.send(400, b'{"error":"Bad JSON"}', "application/json")
                token = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
                q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
                try:
                    status, out = app.api(method, url.path, q, body, token)
                except Exception as e:
                    print(f"{method} {url.path}: {e!r}", file=sys.stderr, flush=True)
                    status, out = 500, {"error": "Server error"}
                return self.send(status, json.dumps(out).encode(), "application/json")
            if method != "GET":
                return self.send(405, b"", "text/plain")
            name = "index.html" if url.path == "/" else url.path.lstrip("/")
            full = os.path.realpath(os.path.join(WEB, name))
            if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
                return self.send(404, b"Not found", "text/plain")
            with open(full, "rb") as f:
                self.send(200, f.read(), MIME.get(os.path.splitext(full)[1], "application/octet-stream"))

        def do_GET(self):
            self.dispatch("GET")

        def do_POST(self):
            self.dispatch("POST")

        def do_DELETE(self):
            self.dispatch("DELETE")

    return Handler


class Server(ThreadingHTTPServer):
    # A page opens many connections at once; the standard queue of 5 overflows.
    request_queue_size = 128


def load_config():
    path = os.environ.get("TUBE_CONFIG") or os.path.join(HERE, "tube.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["data_dir"] = os.path.normpath(os.path.join(os.path.dirname(path), cfg.get("data_dir", "../data")))
    if cfg.get("cookies"):
        cfg["cookies"] = os.path.normpath(os.path.join(os.path.dirname(path), cfg["cookies"]))
    if not cfg.get("token"):
        raise SystemExit("tube.json needs a token")
    return cfg


def main():
    cfg = load_config()
    os.makedirs(cfg["data_dir"], exist_ok=True)
    app = App(cfg)
    app.seed(os.path.join(HERE, "channels.seed.json"))
    threading.Thread(target=app.refresher, daemon=True).start()
    if app.download_dir:
        if not os.path.isdir(app.download_dir):
            raise SystemExit(f"download_dir {app.download_dir} does not exist")
        threading.Thread(target=app.downloader, daemon=True).start()
    server = Server((cfg.get("bind", "0.0.0.0"), int(cfg.get("port", 8791))), make_handler(app))
    print(f"tube on :{server.server_address[1]}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
