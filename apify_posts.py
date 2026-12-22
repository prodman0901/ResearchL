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
    from india import FOREIGN_RE
    from india import india_evidence
    place_ok = bool(INDIA.search(text)) or (os.getenv("APIFY_NO_CITY", "yes") == "yes" and india_evidence(text) and not FOREIGN_RE.search(text[:1500]))      # a search without a city still needs Indian evidence in the post (India, LPA, CTC, rupees, notice period, +91 ...)
    ok = P["is_hiring"] and rel and place_ok and not PHARMA_RE.search(f"{text[:1500]} {P['company']}") and not too_senior(text[:3000])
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
    scored = []
    for idx, kw in enumerate(keywords):
        r = st.get(kw)
        if not r:
            scored.append((1e9, -idx, kw)); continue
        runs, fetched, kept = int(r[1] or 0), int(r[2] or 0), int(r[3] or 0)
        try:
            last = datetime.strptime(r[4], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            last = now - timedelta(days=30)
        if runs >= 3 and kept == 0 and now - last < timedelta(days=7):
            continue                                                  # resting
        scored.append((((kept + 0.5) / (fetched + 5) + (now - last).days * 0.001) * LEARNED.get(kw.lower(), 1.0), -idx, kw))
    scored.sort(reverse=True)
    return [kw for _, _, kw in scored[:limit]]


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


# ---- daily spend cap (all Apify runs of the IST day share it) ----------------------------------------------------------------------
DAILY_USD = float(os.getenv("APIFY_DAILY_USD") or "1.20")
SPEND_TAB = "apify_spend"


def _today_ist():
    return (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")


def spent_today(sp):
    try:
        return sum(float(r[2] or 0) for r in sp.worksheet(SPEND_TAB).get_all_values()[1:] if len(r) > 2 and r[0] == _today_ist())
    except Exception:
        return 0.0


def remaining_today(sp):
    """Dollars still allowed today (IST) under the daily cap."""
    return max(0.0, DAILY_USD - spent_today(sp))


def record_spend(sp, usd, label=""):
    if sp is None or not usd:
        return
    try:
        try:
            ws = sp.worksheet(SPEND_TAB)
        except Exception:
            ws = sp.add_worksheet(SPEND_TAB, 1000, 4); ws.update(range_name="A1", values=[["date_ist", "time_utc", "usd", "run"]])
        ws.append_rows([[_today_ist(), datetime.now(timezone.utc).strftime("%H:%M"), round(float(usd), 4), label]], value_input_option="RAW", insert_data_option="INSERT_ROWS")
    except Exception as e:
        print(f"[warn] could not record Apify spend: {e}")
