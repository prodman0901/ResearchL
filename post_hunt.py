"""Fully automatic LinkedIn hiring-post discovery. Every run (every 30 minutes) takes the next few queries from a large rotating set, searches with a real headless
browser (Yahoo, Bing, Brave), skips posts already seen, opens each new post, keeps only live product openings you would apply to (India / named place),
adds them to Sheet1 + the history tabs, and (unless switched off) queues the first email through the normal path. No manual step, no API key.
Small bursts from a fresh runner IP are what the search engines tolerate; big bursts get throttled, so the work is spread over the day."""
import itertools, json, os, re, sys
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

ROLES = ['"product manager"', '"senior product manager"', '"product manager II"', '"technical product manager"', '"product owner"', '"product manager" "PM-2"']
DOMAINS = ["fintech", "payments", "lending", "wealthtech", "banking", "insurance", "AI", "SaaS", "B2B", "B2C", "consumer app", "ecommerce", "D2C", "marketplace", "gaming", "edtech", "healthtech",
           "logistics", "supply chain", "travel", "mobility", "food delivery", "quick commerce", "retail", "proptech real estate", "media OTT", "adtech", "telecom", "cleantech energy",
           "agritech", "HR tech", "cybersecurity", "data analytics", "cloud", "developer tools", "IoT hardware", "automotive", "social", "content creator", "crypto web3", "growth", "platform",
           "enterprise", "mobile app", "voice AI", "generative AI", "chatbot", "CRM", "martech", "government public sector", "manufacturing", "hospitality", "sports", "music audio", "video streaming"]   # every domain except pharma / life sciences
import india
CITIES = list(india.TIER1) + ["India"]            # tier-1 cities: searched most; tier-2 cities (every other Indian city) get their own, lighter set below
CITIES2 = list(india.TIER2)
EXPERIENCE = ['"3-6 years"', '"2-4 years"', '"4-7 years"', '"3-5 years"', '"5 years"', '"4+ years"']
# phrasings copied from real posts: "We're Hiring | Product Manager | Bangalore", "Hiring: Product Manager", "Share your updated CV", "Immediate joiners", "Experience: 3-6 years"
PER_RUN = int(os.getenv("HUNT_QUERIES", "9"))
MAX_OPEN = int(os.getenv("HUNT_MAX_OPEN", "20"))


def bank():
    """Product-role queries for India: role x city in the real post phrasings, role x domain x city, role x experience band x city, and 'share your CV' / 'immediate joiners' variants."""
    out = []
    for role, city in itertools.product(ROLES, CITIES):
        out += [f'"we\'re hiring" {role} {city} site:linkedin.com/posts', f'"we are hiring" {role} {city} site:linkedin.com/posts', f'hiring {role} {city} "apply" site:linkedin.com/posts',
                f'{role} {city} "share your updated CV" site:linkedin.com/posts', f'{role} {city} "immediate joiners" site:linkedin.com/posts', f'"looking for" {role} {city} "join our team" site:linkedin.com/posts']
    for role, city in itertools.product(ROLES[:3], CITIES2):                 # every other Indian city: a few phrasings each
        out += [f'"we\'re hiring" {role} {city} site:linkedin.com/posts', f'hiring {role} {city} "apply" site:linkedin.com/posts', f'{role} {city} "share your updated CV" site:linkedin.com/posts']
    for role, dom, city in itertools.product(ROLES[:3], DOMAINS, CITIES[:8]):
        out.append(f'hiring {role} {dom} {city} site:linkedin.com/posts')
    for role, ex, city in itertools.product(ROLES[:3], EXPERIENCE, CITIES[:8]):
        out.append(f'hiring {role} {ex} {city} site:linkedin.com/posts')
    return sorted(dict.fromkeys(out), key=lambda q: hash_key(q))              # fixed, well-mixed order (same on every run)


# ---- hashtag family (reverse-engineered from real posts: authors open with '#hiring #productmanager #bangalorejobs ...'; the engines match those tags as words) ----
TAG_HIRING = ["#hiring", "#wearehiring", "#nowhiring", "#urgenthiring", "#jobopening", "#hiringalert", "#productjobs"]
TAG_ROLES = ["#productmanager", "#productmanagement", "#seniorproductmanager", "#aiproductmanager", "#productowner", "#technicalproductmanager", "#productmanagerjobs", "#pmjobs", "#productmanagers"]
TAG_PLACES = india.tags(tier1_only=True)                       # #bangalorejobs, #mumbaijobs ... for the big cities
TAG_PLACES2 = [t for t in india.tags() if t not in TAG_PLACES]     # #kochijobs, #jaipurjobs, #coimbatorejobs ... every other city
TAG_DOMAINS = ["#fintech", "#payments", "#lending", "#banking", "#insurance", "#lifeinsurance", "#wealthtech", "#saas", "#ai", "#genai", "#edtech", "#healthtech", "#gaming", "#ecommerce",
               "#marketplace", "#logistics", "#proptech", "#realestate", "#adtech", "#martech", "#cybersecurity", "#datascience", "#analytics", "#cloud", "#b2b", "#d2c", "#startup", "#startups",
               "#mobility", "#traveltech", "#foodtech", "#retail", "#telecom", "#cleantech", "#agritech", "#hrtech", "#crypto", "#web3", "#iot", "#automotive", "#media", "#ott", "#sports"]   # every domain except pharma


def tag_bank():
    """Hashtag-pattern queries: hiring tag + role tag + place tag, and hiring tag + role tag + domain tag (+ India)."""
    out = []
    for hi, role, place in itertools.product(TAG_HIRING[:4], TAG_ROLES, TAG_PLACES):
        out.append(f"{hi} {role} {place} site:linkedin.com/posts")
    for role, dom in itertools.product(TAG_ROLES[:6], TAG_DOMAINS):
        out.append(f"#hiring {role} {dom} India site:linkedin.com/posts")
    for hi, role, place in itertools.product(TAG_HIRING[:2], TAG_ROLES[:5], TAG_PLACES2):
        out.append(f"{hi} {role} {place} site:linkedin.com/posts")
    for hi, role in itertools.product(TAG_HIRING, TAG_ROLES):
        out.append(f"{hi} {role} India site:linkedin.com/posts")
    return sorted(dict.fromkeys(out), key=lambda q: hash_key(q))


def hash_key(q):
    import hashlib
    return hashlib.md5(q.encode()).hexdigest()


def boosted(qs, w, m, slot):
    """m queries from `qs`, drawn from the ones whose city replied best (learned weights); the rest of the slots keep the normal rotation."""
    cities = {k[1]: v for k, v in w.items() if k[0] == "city" and v > 1.0}
    if not cities or m <= 0:
        return []
    score = lambda q: max([v for c, v in cities.items() if c and c != "?" and c in q.lower()] or [1.0])
    top = sorted(qs, key=lambda q: -score(q))[:max(3 * m, 12)]
    top = [q for q in top if score(q) > 1.0]
    return [top[(slot * m + i) % len(top)] for i in range(m)] if top else []


def slice_for(now, n=PER_RUN, w=None):
    """The queries for this half-hour slot: two thirds from the hashtag family (the best yield: ~3 posts a query), the rest from the text family. Each bank is walked in order."""
    slot = (now.timetuple().tm_yday * 48 + now.hour * 2 + (1 if now.minute >= 30 else 0))
    k = (2 * n) // 3 if n >= 3 else 0
    tags, txt = tag_bank(), bank()
    pick = lambda qs, m: [qs[(slot * m + i) % len(qs)] for i in range(m)]
    base = pick(tags, k) + pick(txt, n - k)
    if w:                                                       # a third of the slots go to the cities whose roles got replies
        extra = boosted(tags + txt, w, n // 3, slot)
        if extra: base = base[:n - len(extra)] + extra
    return list(dict.fromkeys(base))


def reconcile(sp, allv, add_posts):
    """Self-healing: anything this system recorded as added (inbox log 'added', or the history tab) that is no longer in Sheet1 is read again and re-added."""
    ph = allv[0].index("post_url")
    key = lambda u: (re.search(r"(?:activity|share|ugcPost)[-:](\d{16,20})", u or "") or [0, (u or "").split("?")[0]])[1]
    have = {key(r[ph]) for r in allv[1:] if len(r) > ph}
    try:                                                          # rows you (or a cleanup) removed on purpose are never re-added
        for w in sp.worksheets():
            if w.title.startswith("removed_"):
                v = w.get_all_values()
                if v and "post_url" in v[0]:
                    c = v[0].index("post_url"); have |= {key(r[c]) for r in v[1:] if len(r) > c and r[c]}
    except Exception as e:
        print(f"[warn] removed tabs unreadable: {type(e).__name__}")
    lost = []
    try:
        for r in sp.worksheet("post_inbox").get_all_values()[1:]:
            if len(r) > 2 and r[2] == "added" and key(r[0]) not in have: lost.append(r[0])
    except Exception:
        pass
    items = []
    try:
        for r in sp.worksheet("posts_history").get_all_values()[1:]:
            if len(r) > 13 and key(r[1]) not in have and r[1] not in lost:
                items.append({"src": f"rec{len(items)}", "url": r[1], "title": "", "text": r[13], "author": r[2], "profile": ""})
    except Exception:
        pass
    lost = list(dict.fromkeys(lost))[:25]
    if not lost and not items:
        return
    print(f"RECONCILE {len(lost)} inbox-added + {len(items)} history posts missing from Sheet1: re-adding")
    opened = add_posts.read(lost) if lost else []
    for i, x in enumerate(opened): x["src"] = f"lost{i}"
    add_posts.process(opened + items[:25], True)


def main(qs=None):
    import add_posts, browser_search, post_inbox
    from rssjobs import history
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    now = datetime.now(timezone.utc)
    allv = sp.sheet1.get_all_values()
    reconcile(sp, allv, add_posts)
    try:
        import learn; wts = learn.weights(sp)
    except Exception:
        wts = {}
    qs = qs or slice_for(now, PER_RUN, wts)
    print(f"HUNT {len(qs)} queries (bank of {len(bank())}):", *[q[:80] for q in qs], sep="\n   ")
    found = browser_search.search(qs, retries=1, pause=(3, 6))
    inbox = post_inbox.tab(sp)
    def key(u):
        m = re.search(r"(?:activity|share|ugcPost)[-:](\d{16,20})", u or "")
        return m.group(1) if m else (u or "").split("?")[0].split("#")[0]
    known = {key(r[allv[0].index("post_url")]) for r in allv[1:] if len(r) > allv[0].index("post_url")} | {key(u) for u in inbox.col_values(1)[1:]}
    fresh = [p for p in found if key(p["link"]) not in known][:MAX_OPEN]
    print(f"HUNT search found {len(found)} posts, {len(fresh)} new")
    import posts_today
    if not fresh:
        posts_today.build(sp)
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
    inbox.append_rows(rows, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    print("HUNT done:", {s: sum(1 for r in rows if r[2] == s) for s in ("added", "skipped", "unreadable")})
    posts_today.build(sp)


if __name__ == "__main__":
    main()
