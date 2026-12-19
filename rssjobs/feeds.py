"""Source manager: the feed list and metadata. Public feeds live in rss_feeds.txt (name|url); private Google Alerts feed URLs
come from the RSS_FEED_URLS secret (one URL per line, optional 'name|' prefix) so they never sit in the public repo."""
import os


def load(path="rss_feeds.txt"):
    out = []
    if os.path.exists(path):
        for ln in open(path, encoding="utf-8"):
            ln = ln.strip()
            if ln and not ln.startswith("#"):
                out.append(ln)
    out += [x.strip() for x in os.getenv("RSS_FEED_URLS", "").splitlines() if x.strip() and not x.strip().startswith("#")]
    feeds, seen = [], set()
    for ln in out:
        name, _, url = ln.partition("|") if "|" in ln.split("http")[0] + "|" else ("", "", ln)
        if not url:
            name, url = "", ln
        url = url.strip()
        if not url.startswith("http") or url in seen:
            continue
        seen.add(url)
        kind = "alerts" if "google.com/alerts/feeds" in url else "news" if "news.google.com/rss" in url else "feed"
        feeds.append({"name": (name.strip() or url.split("/")[2] + ("#alert" if kind == "alerts" else "")), "url": url, "kind": kind})
    return feeds
