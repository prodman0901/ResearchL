"""Free (no Apify) LinkedIn hiring-post / job finder using only public, logged-out pages.
Approaches (each returns items shaped like the Apify post items tracker.to_row/keep expect):
  1. guest_jobs()      LinkedIn jobs-guest search cards + jobPosting detail (description, employer apply URL)
  2. web_posts()       public web search (DuckDuckGo HTML, Bing) for site:linkedin.com/posts hiring posts, then the public post page
  3. (post pages)      og:description / ld+json SocialMediaPosting of each public post URL (used by 2)
Never logs in, never solves captchas, 1-2 req/s, stops a source on 429/403/999. Toggle: ENABLE_LINKEDIN_FREE (default true).
"""
import html as H, json, os, re, sys, time
from urllib.parse import quote_plus, unquote, urlparse, parse_qs
import requests
import li_apply

ENABLE = os.getenv("ENABLE_LINKEDIN_FREE", os.getenv("ENABLE_FREE_LINKEDIN", "true")).lower() == "true"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}
DELAY = float(os.getenv("LI_FREE_DELAY", "1.5"))
STATS = {}                       # source -> {"requests":n,"blocked":n,"last_status":code}
INDIA_CITIES = ["India", "Bengaluru", "Gurugram", "Mumbai", "Hyderabad", "Pune", "Delhi", "Noida", "Chennai"]
BLOCK = {429, 403, 999}
_blocked = set()


def _get(src, url, **kw):
    """Polite GET. Returns text or '' ; marks the source blocked on 429/403/999."""
    if src in _blocked:
        return ""
    st = STATS.setdefault(src, {"requests": 0, "blocked": 0, "ok": 0, "last_status": 0})
    time.sleep(DELAY)
    st["requests"] += 1
    try:
        r = requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=20, **kw)
    except Exception as e:
        st["last_status"] = f"err:{type(e).__name__}"
        return ""
    st["last_status"] = r.status_code
    if r.status_code in BLOCK:
        st["blocked"] += 1; _blocked.add(src)
        print(f"[li_free] {src} blocked ({r.status_code}); stopping this source", file=sys.stderr)
        return ""
    if r.status_code != 200:
        return ""
    st["ok"] += 1
    return r.text


def load_titles(path="job_titles.txt", limit=None):
    with open(path) as f:
        t = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    return t[:limit] if limit else t


def _item(content, name, author_url, posted, url, **extra):
    return {"content": content, "author": {"name": name, "linkedinUrl": author_url}, "postedAt": posted,
            "linkedinUrl": url, "engagement": {"likes": 0, "comments": 0, "shares": 0}, **extra}


# ---------- approach 1: guest job search ------------------------------------------------------------------------
CARD_RE = re.compile(r"<li>.*?</li>", re.S)
def _t(pat, s):
    m = re.search(pat, s, re.S)
    return H.unescape(re.sub(r"<[^>]+>|\s+", " ", m.group(1))).strip() if m else ""


def parse_cards(htm):
    out = []
    for c in CARD_RE.findall(htm):
        m = re.search(r"jobPosting:(\d+)", c)
        if not m:
            continue
        link = re.search(r'href="(https://[^"]*linkedin\.com/jobs/view/[^"?]+)', c)
        out.append({"id": m.group(1), "title": _t(r'base-search-card__title[^>]*>(.*?)</h3>', c),
                    "company": _t(r'base-search-card__subtitle[^>]*>(.*?)</h4>', c),
                    "company_url": (re.search(r'base-search-card__subtitle.*?href="([^"?]+)', c, re.S) or [None, ""])[1],
                    "location": _t(r'job-search-card__location[^>]*>(.*?)</span>', c),
                    "posted": (re.search(r'datetime="([^"]+)"', c) or [None, ""])[1],
                    "url": (link.group(1) if link else f"https://www.linkedin.com/jobs/view/{m.group(1)}")})
    return out


def job_detail(jid):
    """(description text, employer apply url) from the public guest posting endpoint."""
    t = _get("li_detail", f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{jid}")
    if not t:
        return "", ""
    d = re.search(r'show-more-less-html__markup[^>]*>(.*?)</div>', t, re.S)
    desc = H.unescape(re.sub(r"<br\s*/?>|</p>|</li>", "\n", d.group(1))) if d else ""
    desc = re.sub(r"<[^>]+>", "", desc).strip()
    apply = ""
    m = None
    for pat in (r'id="applyUrl"[^>]*>\s*<!--"?([^"<>]+)"?-->', r'offsite"[^>]*href="([^"]+)"', r'href="([^"]*externalApply[^"]+)"'):
        m = re.search(pat, H.unescape(t))
        if m:
            link = m.group(1); q = parse_qs(urlparse(link).query)
            apply = unquote((q.get("url") or q.get("applyUrl") or [""])[0]) or ("" if "linkedin.com" in link else link)
            if apply: break
    return desc, apply


def guest_jobs(titles=None, locations=None, pages=1, hours=24, max_detail=40, role_filter=None):
    """Search cards for titles x locations (India first), then fetch descriptions for cards passing role_filter."""
    titles = titles or load_titles(limit=int(os.getenv("LI_FREE_TITLES", "6")))
    locations = locations or INDIA_CITIES[:int(os.getenv("LI_FREE_LOCS", "4"))]
    seen, cards = set(), []
    for t in titles:
        for loc in locations:
            for p in range(pages):
                u = ("https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=" + quote_plus(t)
                     + "&location=" + quote_plus(loc) + f"&f_TPR=r{hours * 3600}&start={p * 25}")
                got = parse_cards(_get("li_search", u))
                new = [c for c in got if c["id"] not in seen]
                seen.update(c["id"] for c in new); cards += new
                if len(got) < 25:
                    break
    items = []
    for c in cards:
        if role_filter and not role_filter(c["title"]):
            continue
        desc, apply = ("", "")
        if len(items) < max_detail:
            desc, apply = job_detail(c["id"])
        content = f"{c['title']} | {c['company']} | {c['location']}\n{desc}\n" + (f"Apply: {apply}" if apply else f"Apply: {c['url']}")
        items.append(_item(content, c["company"], c["company_url"], c["posted"], c["url"], _src="guest_jobs", _apply=apply))
    STATS.setdefault("guest_jobs_cards", {})["cards"] = len(cards)
    return items


# ---------- approach 2/3: hiring posts via public web search + public post pages ----------------------------------
POST_URL_RE = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:posts|feed/update)/[^\s\"'<>&?#]+")
DEFAULT_QUERIES = [
    'site:linkedin.com/posts "we are hiring" "product manager" India',
    'site:linkedin.com/posts "hiring" "senior product manager" Bangalore',
    'site:linkedin.com/posts "hiring" "product manager" Gurgaon',
    'site:linkedin.com/posts "hiring" "product manager" Mumbai',
    'site:linkedin.com/posts "hiring" "product manager" Hyderabad',
    'site:linkedin.com/posts "I\'m hiring" "product manager"',
    'site:linkedin.com/posts "looking for" "product manager" India "send your resume"',
]


def search_engine_urls(q, engines=("ddg", "bing")):
    urls = []
    if "ddg" in engines:
        t = _get("ddg", "https://html.duckduckgo.com/html/?q=" + quote_plus(q) + "&df=w")
        for m in re.finditer(r'uddg=([^&"]+)', t):
            urls += POST_URL_RE.findall(unquote(m.group(1)))
        urls += POST_URL_RE.findall(t)
    if "bing" in engines:
        t = _get("bing", "https://www.bing.com/search?q=" + quote_plus(q) + "&filters=ex1%3a%22ez2%22&count=30")
        t = H.unescape(t)
        urls += [unquote(u) for u in POST_URL_RE.findall(t)]
        import base64                       # Bing wraps results as bing.com/ck/a?...&u=a1<base64(url)>
        for b in re.findall(r"[?&;]u=a1([A-Za-z0-9_\-]+)", t):
            try:
                urls += POST_URL_RE.findall(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode("utf8", "ignore"))
            except Exception:
                pass
    for eng, url in (("yahoo", "https://search.yahoo.com/search?p=" + quote_plus(q) + "&fr2=sb-top&btf=w"),
                     ("mojeek", "https://www.mojeek.com/search?q=" + quote_plus(q))):
        if eng in engines:
            t = _get(eng, url)
            urls += [unquote(u) for u in POST_URL_RE.findall(unquote(H.unescape(t)))]
    if "brave" in engines and os.getenv("BRAVE_API_KEY"):
        try:
            r = requests.get("https://api.search.brave.com/res/v1/web/search", params={"q": q, "count": 20, "freshness": "pw"},
                             headers={"X-Subscription-Token": os.environ["BRAVE_API_KEY"], "Accept": "application/json"}, timeout=20)
            urls += [x["url"] for x in r.json().get("web", {}).get("results", []) if "linkedin.com/posts" in x["url"]]
        except Exception:
            pass
    return list(dict.fromkeys(u.rstrip("/.,") for u in urls))


def post_page(url):
    """Public post page -> item (text from ld+json articleBody, else og:description)."""
    t = _get("li_post", url)
    if not t:
        return None
    body, name, aurl, date = "", "", "", ""
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', t, re.S):
        try:
            j = json.loads(m.group(1))
        except Exception:
            continue
        for o in (j if isinstance(j, list) else [j]):
            if isinstance(o, dict) and o.get("@type") in ("SocialMediaPosting", "Article", "DiscussionForumPosting"):
                body = o.get("articleBody") or o.get("text") or body
                a = o.get("author") or {}
                name, aurl = a.get("name", ""), a.get("url", "")
                date = o.get("datePublished", "")
    if not body:
        m = re.search(r'property="og:description"\s+content="([^"]*)"', t) or re.search(r'content="([^"]*)"\s+property="og:description"', t)
        body = H.unescape(m.group(1)) if m else ""
    if not name:
        m = re.search(r'property="og:title"\s+content="([^"]*)"', t)
        name = H.unescape(m.group(1)).split(" on LinkedIn")[0] if m else ""
    return _item(H.unescape(body), name, aurl, date, url.split("?")[0], _src="web_posts") if body else None


def web_posts(queries=None, engines=("ddg", "bing", "brave"), max_pages=40):
    urls = []
    for q in (queries or DEFAULT_QUERIES):
        urls += search_engine_urls(q, engines)
    urls = list(dict.fromkeys(urls))
    STATS.setdefault("web_posts_urls", {})["urls"] = len(urls)
    items = []
    for u in urls[:max_pages]:
        it = post_page(u)
        if it:
            items.append(it)
    return items


def fetch_all(role_filter=None):
    """Drop-in for tracker.fetch(): all free LinkedIn items (jobs + posts). Empty list when disabled."""
    if not ENABLE:
        return []
    return guest_jobs(role_filter=role_filter) + web_posts()
