"""Keyless web search through a real headless browser (Playwright): no API, no key. Used to find public LinkedIn hiring posts.
Yahoo (past week) is the main engine; Brave is the backup. Google/Startpage/Ecosia/Yandex block datacenter IPs, so they are not used."""
import base64, os, re, time, random, sys
from urllib.parse import quote_plus, unquote

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
ENGINES = {
    "yahoo": "https://search.yahoo.com/search?p={q}&n=30" + os.getenv("BS_YAHOO_WINDOW", ""),
    "bing": "https://www.bing.com/search?q={q}&count=30&setlang=en-IN",
    "brave": "https://search.brave.com/search?q={q}&source=web" + os.getenv("BS_BRAVE_WINDOW", ""),
}
JS = """() => {
  const out = [];
  for (const a of document.querySelectorAll('a[href]')) {
    const h = a.href || '';
    if (!/linkedin\\.com|\\/RU=|bing\\.com\\/ck\\/a/.test(h)) continue;
    const box = a.closest('div.algo, li, div.snippet, div.result, article') || a.parentElement;
    out.push({href: h, title: (a.innerText || '').trim().slice(0, 160), text: ((box && box.innerText) || '').trim().slice(0, 600)});
  }
  return out;
}"""
KEEP = re.compile(r"^https?://(?:www|in)\.linkedin\.com/(posts|feed/update)/", re.I) if not os.getenv("BS_ANY_HOST") else re.compile(r"linkedin\.com/(posts|feed/update)/", re.I)   # main + India sites only (ru./de./es. are other countries)


ANY_JS = """() => [...document.querySelectorAll('a[href]')].map(a => { const box = a.closest('div.algo, li, div.snippet, div.result, article') || a.parentElement; return {href: a.href || '', title: (a.innerText || '').trim().slice(0, 160), text: ((box && box.innerText) || '').trim().slice(0, 900)}; })"""
PROFILE_MODE = [False]          # True: collect linkedin.com/in/ profile links (senior product people) instead of posts
KEEP_PROFILE = re.compile(r"^https?://(?:www|in)\.linkedin\.com/in/[^/]+/?$", re.I)


def post_age_days(link):
    """LinkedIn post ids (activity-/share-/ugcPost- followed by 19 digits) carry the posting time: id >> 22 = unix ms."""
    m = re.search(r"(?:activity|share|ugcPost)[-:](\d{18,19})", link)
    if not m:
        return None
    return (time.time() * 1000 - (int(m.group(1)) >> 22)) / 86400000


def _real(href):
    m = re.search(r"/RU=([^/]+)/R[KS]=", href)            # Yahoo wraps results in a redirect
    if m:
        return unquote(m.group(1))
    m = re.search(r"bing\.com/ck/a\?.*?[&?]u=a1([A-Za-z0-9_\-]+)", href)     # Bing: u=a1 + base64url(real link)
    if m:
        try:
            b = m.group(1); return base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode("utf-8", "ignore")
        except Exception:
            return href
    return href


def variants(q, n):
    """The query first as written, then looser spellings: quotes removed, then site: replaced by plain words."""
    v = [q, q.replace('"', ""), re.sub(r"site:\S+", "linkedin posts", q).replace('"', "")]
    out = []
    for x in v:
        x = re.sub(r"\s+", " ", x).strip()
        if x not in out:
            out.append(x)
    return out[:n + 1]


def _one(pg, eng, q, seen, res, dead):
    """Run one query on one engine; return how many new posts it added (None = engine blocked)."""
    pg.goto(ENGINES[eng].format(q=quote_plus(q)), wait_until="domcontentloaded", timeout=30000)
    pg.wait_for_timeout(2000)
    if re.search(r"captcha|unusual traffic|are you a robot|Just a moment", pg.content()[:6000], re.I):
        dead.add(eng); print(f"[info] browser search: {eng} blocked, skipping it", file=sys.stderr); return None
    items = pg.evaluate(ANY_JS if PROFILE_MODE[0] == "any" else JS)
    if os.getenv("BS_DEBUG"):
        print(f"DEBUG {eng} {q[:50]!r}: {len(items)} anchors, html {len(pg.content())}")
    got = 0
    for it in items:
        link = _real(it["href"]).split("?")[0].split("#")[0]
        if (not re.match(r"https?://", link) if PROFILE_MODE[0] == "any" else not (KEEP_PROFILE if PROFILE_MODE[0] else KEEP).search(link)) or link in seen:
            continue
        age = post_age_days(link)
        if age is not None and age > float(os.getenv("BS_MAX_DAYS") or "5"):
            continue                                           # an old post: the role is probably filled
        seen.add(link); got += 1
        res.append({"link": link, "title": it["title"], "text": it["text"], "age_days": age})
    return got


def search(queries, engines=("yahoo", "bing", "brave"), pause=(4, 8), limit=None, retries=None, profiles=False):   # profiles: False = LinkedIn posts, True = LinkedIn profiles, 'any' = any result with its snippet text
    """Return [{link, title, text}] for LinkedIn post links found by the queries (deduped).
    A query that finds nothing is retried (RETRIES, default 2) with looser wording, a fresh browser context and a growing pause."""
    from playwright.sync_api import sync_playwright
    retries = int(os.getenv("BS_RETRIES", "2")) if retries is None else retries
    PROFILE_MODE[0] = profiles
    seen, res = set(), []
    stats = {"queries": 0, "retried": 0, "recovered": 0, "empty": 0}
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        dead = set()
        for q in queries:
            stats["queries"] += 1
            got = 0
            for attempt, v in enumerate(variants(q, retries)):
                if attempt:
                    stats["retried"] += 1
                    time.sleep(random.uniform(*pause) * (1 + attempt))          # back off before each retry
                ctx = b.new_context(user_agent=UA, locale="en-IN", viewport={"width": 1366, "height": 900})
                ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
                pg = ctx.new_page()
                try:
                    for eng in engines:
                        if eng in dead:
                            continue
                        try:
                            n = _one(pg, eng, v, seen, res, dead)
                        except Exception as e:
                            print(f"[warn] browser search {eng}: {type(e).__name__}: {str(e)[:80]}", file=sys.stderr); continue
                        if n:
                            got += n; break                                  # the first engine that answers is enough
                        time.sleep(random.uniform(1, 3))
                finally:
                    ctx.close()
                if got:
                    if attempt: stats["recovered"] += 1
                    break
                if len(dead) == len(engines):
                    break
            if not got:
                stats["empty"] += 1
            if len(dead) == len(engines) or (limit and len(res) >= limit):
                break
            time.sleep(random.uniform(*pause))
        b.close()
    print(f"browser_search: {stats['queries']} queries, {stats['retried']} retries, {stats['recovered']} recovered by a retry, {stats['empty']} still empty, {len(res)} posts", file=sys.stderr)
    return res


if __name__ == "__main__":
    qs = sys.argv[1:] or ['"we are hiring" "product manager" India site:linkedin.com/posts']
    r = search(qs)
    print(f"BROWSER_SEARCH {len(r)} posts")
    for x in r[:40]:
        print("POST", x["link"], "| age", None if x["age_days"] is None else round(x["age_days"]), "d |", re.sub(r"\s+", " ", x["text"])[:230])
