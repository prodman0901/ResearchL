"""Apify is used ONLY for LinkedIn post search (harvestapi/linkedin-post-search). This module makes that spend count:
  - India only, and only posts that contain a role you would apply to (Product Manager / Senior PM level) -- checked with the post parser, not just keywords
  - queries are ranked by what they have actually produced (tab 'apify_post_stats'); queries that keep returning nothing are rested for a week
  - a per-run query cap and a dollar budget stop the spend
Query design comes from real posts: 'We're Hiring | Product Manager | <city>', '#hiring #productmanager #<city>jobs', 'Share your updated CV', 'Experience: 3-6 years'."""
import os, re
from datetime import datetime, timezone, timedelta

from rssjobs import posts as lp

from india import INDIA_RE as INDIA
QUERIES_PER_RUN = int(os.getenv("APIFY_POST_QUERIES", "12"))
BUDGET_USD = float(os.getenv("APIFY_POST_BUDGET_USD", "0.40"))
HEAD = ["keyword", "runs", "fetched", "kept", "last_run"]


def check(post):
    """(ok, parsed, relevant_jobs) for one Apify post item: a live hiring post, India, with at least one apply-worthy role."""
    text = post.get("content") or ""
    a = post.get("author") if isinstance(post.get("author"), dict) else {}
    P = lp.parse(post.get("linkedinUrl") or post.get("url") or "", text, "", a.get("name", ""), a.get("linkedinUrl", ""), source="apify-posts")
    rel = [j for j in P["jobs"] if lp.relevant(j)]
    from roles import PHARMA_RE, too_senior
    ok = P["is_hiring"] and rel and INDIA.search(text) and not PHARMA_RE.search(f"{text[:1500]} {P['company']}") and not too_senior(text[:3000])
    return bool(ok), P, rel


def _tab(sp):
    try:
        return sp.worksheet("apify_post_stats")
    except Exception:
        ws = sp.add_worksheet("apify_post_stats", 300, len(HEAD)); ws.update(range_name="A1", values=[HEAD]); return ws


def _load(sp):
    try:
        return {r[0]: r for r in _tab(sp).get_all_values()[1:] if r and r[0]}
    except Exception:
        return {}


LEARNED = {}          # {query_lower: weight} from learn.py (replies per query), filled by plan()


def plan(sp, keywords, limit=None, now=None):
    """Best queries first: never-run queries, then by kept/fetched; a query with 3+ runs and 0 kept rests until a week after its last run."""
    limit = limit or QUERIES_PER_RUN
    now = now or datetime.now(timezone.utc)
    st = _load(sp) if sp is not None else {}
    try:
        import learn
        LEARNED.update({k[1]: v for k, v in learn.weights(sp).items() if k[0] == "found by query"} if sp is not None else {})
    except Exception:
        pass
    scored = []
    for kw in keywords:
        r = st.get(kw)
        if not r:
            scored.append((1e9, kw)); continue
        runs, fetched, kept = int(r[1] or 0), int(r[2] or 0), int(r[3] or 0)
        try:
            last = datetime.strptime(r[4], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            last = now - timedelta(days=30)
        if runs >= 3 and kept == 0 and now - last < timedelta(days=7):
            continue                                                  # resting
        scored.append((((kept + 0.5) / (fetched + 5) + (now - last).days * 0.001) * LEARNED.get(kw.lower(), 1.0), kw))
    scored.sort(reverse=True)
    return [kw for _, kw in scored[:limit]]


def record(sp, results, now=None):
    """results: {keyword: (fetched, kept)} -> update the stats tab."""
    if sp is None or not results:
        return
    day = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    try:
        ws = _tab(sp); st = _load(sp)
        for kw, (f, k) in results.items():
            r = st.get(kw, [kw, "0", "0", "0", ""])
            st[kw] = [kw, int(r[1] or 0) + 1, int(r[2] or 0) + f, int(r[3] or 0) + k, day]
        ws.clear(); ws.update(range_name="A1", values=[HEAD] + [list(v) for v in st.values()], value_input_option="RAW")
    except Exception as e:
        print(f"[warn] apify_post_stats: {str(e)[:100]}")


def archive(sp, parsed):
    """Keep the apply-worthy posts (and only those) in the SQLite history and the Sheet history tabs."""
    try:
        from rssjobs import db, history
        c = db.connect()
        for P in parsed:
            db.store_post(c, P, relevant=lp.relevant)
        c.commit(); history.export(sp, c)
    except Exception as e:
        print(f"[warn] apify archive: {str(e)[:100]}")
