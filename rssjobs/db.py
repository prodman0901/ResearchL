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
    CREATE TABLE IF NOT EXISTS authors(author_id TEXT PRIMARY KEY, name TEXT, profile TEXT, author_type TEXT, first_seen REAL);
    CREATE TABLE IF NOT EXISTS posts(post_id TEXT PRIMARY KEY, url_original TEXT, url_resolved TEXT, author_id TEXT, author TEXT, author_type TEXT, company TEXT, company_mentioned TEXT,
                                     post_type TEXT, is_hiring INT, hiring_score INT, hashtags TEXT, text TEXT, posted_at TEXT, fingerprint TEXT, collected_at REAL, status TEXT);
    CREATE INDEX IF NOT EXISTS posts_fp ON posts(fingerprint);
    CREATE TABLE IF NOT EXISTS jobs(job_id TEXT PRIMARY KEY, post_id TEXT, role TEXT, company TEXT, location TEXT, experience TEXT, skills TEXT, employment_type TEXT,
                                    application_url TEXT, application_email TEXT, application_method TEXT, application_instructions TEXT, relevant INT);
    CREATE TABLE IF NOT EXISTS collection(post_id TEXT, source TEXT, query TEXT, collected_at REAL, dedupe_status TEXT);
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


def store_post(c, p, posted_at="", relevant=lambda j: True):
    """Keep the post (always, with its original text), its author, every job, and how/when it was discovered. Returns 'new' | 'duplicate'."""
    import hashlib
    dup = c.execute("SELECT 1 FROM posts WHERE post_id=? OR fingerprint=?", (p["post_id"], p["fingerprint"])).fetchone()
    status = "duplicate" if dup else "new"
    now = time.time()
    c.execute("INSERT INTO collection VALUES(?,?,?,?,?)", (p["post_id"], p.get("source", ""), p.get("query", ""), now, status))
    if dup:
        return status
    aid = (p.get("author_profile") or p.get("author") or "").lower()[:120]
    if aid:
        c.execute("INSERT OR IGNORE INTO authors VALUES(?,?,?,?,?)", (aid, p.get("author", ""), p.get("author_profile", ""), p.get("author_type", ""), now))
    c.execute("INSERT OR IGNORE INTO posts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (p["post_id"], p["url"], p.get("url_resolved", ""), aid, p.get("author", ""), p.get("author_type", ""), p.get("company", ""), p.get("company_mentioned", ""),
               p["post_type"], int(p["is_hiring"]), p["hiring_score"], p["hashtags"], p["text"], posted_at, p["fingerprint"], now, "hiring" if p["is_hiring"] else "not hiring"))
    for i, j in enumerate(p["jobs"]):
        jid = hashlib.sha1(f"{p['post_id']}|{i}|{j['role']}".encode()).hexdigest()[:16]
        c.execute("INSERT OR IGNORE INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (jid, p["post_id"], j["role"], j.get("company", ""), j.get("location", ""), j.get("experience", ""), j.get("skills", ""), j.get("employment_type", ""),
                   j.get("application_url", ""), j.get("application_email", ""), j.get("application_method", ""), j.get("application_instructions", ""), int(bool(relevant(j)))))
    return status
