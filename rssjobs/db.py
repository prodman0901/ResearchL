"""Persistent SQLite store: feed state (conditional GET, failures), every entry ever seen (deduplication + history), per-run stats."""
import os, sqlite3, time

PATH = os.getenv("RSS_DB", "data/rssjobs.db")


def connect(path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS feeds(url TEXT PRIMARY KEY, name TEXT, etag TEXT, modified TEXT, last_ok REAL, last_error TEXT, fail_streak INT DEFAULT 0);
    CREATE TABLE IF NOT EXISTS entries(uid TEXT PRIMARY KEY, dupkey TEXT, feed TEXT, first_seen REAL, title TEXT, link TEXT,
                                       company TEXT, role TEXT, location TEXT, exp TEXT, status TEXT);
    CREATE INDEX IF NOT EXISTS entries_dupkey ON entries(dupkey);
    CREATE TABLE IF NOT EXISTS runs(ts REAL, feed TEXT, fetched INT, new INT, kept INT, error TEXT);
    """)
    return c


def feed_state(c, url):
    r = c.execute("SELECT etag, modified, fail_streak FROM feeds WHERE url=?", (url,)).fetchone()
    return {"etag": r[0], "modified": r[1], "fails": r[2]} if r else {"etag": None, "modified": None, "fails": 0}


def feed_ok(c, url, name, etag, modified):
    c.execute("INSERT INTO feeds(url,name,etag,modified,last_ok,last_error,fail_streak) VALUES(?,?,?,?,?,NULL,0) "
              "ON CONFLICT(url) DO UPDATE SET name=?, etag=?, modified=?, last_ok=?, last_error=NULL, fail_streak=0",
              (url, name, etag, modified, time.time(), name, etag, modified, time.time()))


def feed_fail(c, url, name, err):
    c.execute("INSERT INTO feeds(url,name,last_error,fail_streak) VALUES(?,?,?,1) "
              "ON CONFLICT(url) DO UPDATE SET name=?, last_error=?, fail_streak=fail_streak+1", (url, name, err[:200], name, err[:200]))


def seen(c, uid, dupkey):
    """True when this exact link, or the same company+role, was already collected (from any feed)."""
    if c.execute("SELECT 1 FROM entries WHERE uid=?", (uid,)).fetchone():
        return True
    return bool(dupkey) and bool(c.execute("SELECT 1 FROM entries WHERE dupkey=?", (dupkey,)).fetchone())


def add_entry(c, uid, dupkey, feed, e, status):
    c.execute("INSERT OR IGNORE INTO entries VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              (uid, dupkey, feed, time.time(), e["title"][:300], e["link"], e.get("company", ""), e.get("role", ""),
               e.get("location", ""), e.get("exp", ""), status))


def log_run(c, feed, fetched, new, kept, error=""):
    c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?)", (time.time(), feed, fetched, new, kept, error[:200]))
