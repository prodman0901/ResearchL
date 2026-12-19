"""Fully automatic LinkedIn hiring-post discovery. Every run (every 30 minutes) takes the next few queries from a large rotating set, searches with a real headless
browser (Yahoo, Bing, Brave), skips posts already seen, opens each new post, keeps only live product openings you would apply to (India / named place),
adds them to Sheet1 + the history tabs, and (unless switched off) queues the first email through the normal path. No manual step, no API key.
Small bursts from a fresh runner IP are what the search engines tolerate; big bursts get throttled, so the work is spread over the day."""
import itertools, json, os, re, sys
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

ROLES = ['"product manager"', '"senior product manager"', '"product manager" fintech', '"product manager" AI', '"product manager" payments', '"product manager" growth',
         '"product manager" SaaS', '"product manager" consumer', '"product manager II" OR "PM-2"', '"product manager" B2B']
CITIES = ["Bangalore", "Bengaluru", "Mumbai", "Delhi NCR", "Gurgaon", "Hyderabad", "Pune", "Chennai", "Noida", "India"]
PHRASES = ['"we are hiring"', '"we\'re hiring"', '"hiring" "apply"', '"opening" "send your resume"', '"looking for" "to join our team"', '"hiring" "share your CV"']
PER_RUN = int(os.getenv("HUNT_QUERIES", "2"))                  # generic queries per run
PER_RUN_CO = int(os.getenv("HUNT_COMPANY_QUERIES", "4"))       # company-specific queries per run (these find far more posts)
MAX_OPEN = int(os.getenv("HUNT_MAX_OPEN", "20"))


def bank():
    combos = [f"{ph} {role} {city} site:linkedin.com/posts" for role, city, ph in itertools.product(ROLES, CITIES, PHRASES)]
    return sorted(combos, key=lambda q: hash_key(q))                     # fixed, well-mixed order (same on every run)


def hash_key(q):
    import hashlib
    return hashlib.md5(q.encode()).hexdigest()


def slice_for(now, n=PER_RUN):
    """The queries for this half-hour slot: the bank is walked in order, so every query comes round once a day or two."""
    qs = bank()
    slot = (now.timetuple().tm_yday * 48 + now.hour * 2 + (1 if now.minute >= 30 else 0))
    start = (slot * n) % len(qs)
    return [qs[(start + i) % len(qs)] for i in range(n)]


def company_names(rows_header, rows):
    """Companies with India roles in Sheet1 (then the rest), plus the seed list. A named company + role + hiring is what the search engines match best."""
    ix = {h: i for i, h in enumerate(rows_header)}
    ci, ky = ix.get("company"), ix.get("country")
    india, other = {}, {}
    for r in rows:
        if ci is None or len(r) <= ci: continue
        n = re.sub(r"\s+", " ", r[ci]).strip()
        if len(n) < 3 or len(n) > 40 or re.search(r"[|\n\"]|confidential|stealth|\bltd\b.*\bltd\b", n, re.I): continue
        (india if ky is not None and len(r) > ky and r[ky].strip().lower() == "india" else other)[n.lower()] = n
    seed = [l.strip() for l in open(os.path.join(os.path.dirname(__file__), "seed_companies.txt"), encoding="utf-8") if l.strip() and not l.startswith("#")]
    for n in seed: india.setdefault(n.lower(), n)
    names = sorted(india.values(), key=hash_key) + sorted((v for k, v in other.items() if k not in india), key=hash_key)
    return names


def company_slice(names, now, n=PER_RUN_CO):
    if not names: return []
    slot = now.timetuple().tm_yday * 48 + now.hour * 2 + (1 if now.minute >= 30 else 0)
    start = (slot * n) % len(names)
    return [f'"{names[(start + i) % len(names)]}" "product manager" hiring site:linkedin.com/posts' for i in range(n)]


def main():
    import add_posts, browser_search, post_inbox
    from rssjobs import history
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    now = datetime.now(timezone.utc)
    allv = sp.sheet1.get_all_values()
    names = company_names(allv[0], allv[1:])
    qs = company_slice(names, now) + slice_for(now, PER_RUN)
    print(f"HUNT {len(qs)} queries ({len(names)} companies known):", *[q[:70] for q in qs], sep="\n   ")
    found = browser_search.search(qs, retries=1, pause=(3, 6))
    inbox = post_inbox.tab(sp)
    def key(u):
        m = re.search(r"(?:activity|share|ugcPost)[-:](\d{16,20})", u or "")
        return m.group(1) if m else (u or "").split("?")[0].split("#")[0]
    known = {key(r[allv[0].index("post_url")]) for r in allv[1:] if len(r) > allv[0].index("post_url")} | {key(u) for u in inbox.col_values(1)[1:]}
    fresh = [p for p in found if key(p["link"]) not in known][:MAX_OPEN]
    print(f"HUNT search found {len(found)} posts, {len(fresh)} new")
    if not fresh:
        return
    opened = add_posts.read([p["link"] for p in fresh])
    for i, x in enumerate(opened):
        x["src"] = f"hunt{i}"
    verdicts = add_posts.process(opened, True, len(fresh)) or {}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    rows, seen_open = [], {x["url"]: x for x in opened}
    got = {key(x["url"]) for x in opened}
    for x in opened:                                                     # remember every post we looked at, so it is never opened twice
        v = verdicts.get(x["src"], ("SKIP", "unknown"))
        rows.append([x["url"], "", "added" if v[0] == "KEEP" else "skipped", "added to Sheet1" if v[0] == "KEEP" else v[1], now, now, "auto-hunt"])
    for p in fresh:
        if key(p["link"]) not in got:
            rows.append([p["link"], "", "unreadable", "could not open the post", now, now, "auto-hunt"])
    inbox.append_rows(rows, value_input_option="RAW")
    print("HUNT done:", {s: sum(1 for r in rows if r[2] == s) for s in ("added", "skipped", "unreadable")})


if __name__ == "__main__":
    main()
