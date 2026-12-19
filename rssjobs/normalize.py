"""Normalizer: one clean record per entry (title, link, text, timestamp); Google Alerts / News redirect links unwrapped."""
import re, html, time, calendar
from urllib.parse import urlparse, parse_qs, unquote, urlunparse

TAG = re.compile(r"<[^>]+>")


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(TAG.sub(" ", s or ""))).strip()


def real_link(u):
    p = urlparse(u or "")
    if p.netloc.endswith("google.com") and p.path == "/url":      # Google Alerts wraps the real link in ?url=
        q = parse_qs(p.query)
        for k in ("url", "q"):
            if q.get(k): return unquote(q[k][0])
    return u or ""


def canonical(u):
    u = real_link(u)
    p = urlparse(u)
    q = "&".join(x for x in p.query.split("&") if x and not re.match(r"(utm_|ref=|source=|trk|fbclid|gclid)", x, re.I))
    return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip("/"), "", q, ""))


def entry(e, feed):
    t = e.get("published_parsed") or e.get("updated_parsed")
    summary = e.get("summary") or (e.get("content") or [{}])[0].get("value", "")
    return {"title": clean(e.get("title")), "link": canonical(e.get("link", "")), "text": clean(summary)[:4000],
            "ts": calendar.timegm(t) if t else time.time(), "feed": feed["name"], "kind": feed["kind"]}
