"""Feed collector: conditional GET (ETag / Last-Modified), parse with feedparser, return raw entries or raise."""
import requests, feedparser

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"}


def fetch(feed, state):
    h = dict(UA)
    if state.get("etag"): h["If-None-Match"] = state["etag"]
    if state.get("modified"): h["If-Modified-Since"] = state["modified"]
    r = requests.get(feed["url"], headers=h, timeout=25)
    if r.status_code == 304:
        return [], state.get("etag"), state.get("modified")
    r.raise_for_status()
    d = feedparser.parse(r.content)
    if d.bozo and not d.entries:
        raise ValueError(f"unparseable feed: {str(d.bozo_exception)[:80]}")
    return d.entries, r.headers.get("ETag"), r.headers.get("Last-Modified")
