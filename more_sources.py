"""Extra free job sources (no paid API / Apify), India first. Every function returns [] on any failure and yields
sources.job(...) dicts. Hooked into sources.collect_jobs behind ENABLE_MORE_SOURCES (default true).
Only public, non-login endpoints; no captcha or login bypass."""
import os, re, sys, time, random
import requests

from roles import ROLE_RE, NOT_WANTED_RE
import sources
from sources import job, strip_html

HDR = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
       "Accept": "application/json, text/plain, */*"}
PM_QUERY = "product manager"
CITIES = ["Bengaluru", "Mumbai", "Delhi NCR", "Hyderabad", "Pune", "Chennai", "Gurugram", "Noida"]
INDIA_OR_REMOTE = re.compile(r"india|bengaluru|bangalore|mumbai|delhi|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata"
                             r"|ahmedabad|jaipur|kochi|chandigarh|indore|remote|anywhere|worldwide|global|apac|asia|work from home", re.I)
INDIA_ONLY = re.compile(r"india|bengaluru|bangalore|mumbai|delhi|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata|ahmedabad", re.I)


def _wanted(title):
    return bool(title and ROLE_RE.search(title) and not NOT_WANTED_RE.search(title))


def _warn(name, e):
    print(f"[warn] more_sources.{name}: {str(e)[:150]}", file=sys.stderr)


def _get(url, **kw):
    r = requests.get(url, headers=kw.pop("headers", HDR), timeout=kw.pop("timeout", 25), **kw)
    r.raise_for_status()
    return r


LAST_RAW = {"n": 0}


def _keep(rows, need_location=True):
    LAST_RAW["n"] = len(rows)
    out = []
    for j in rows:
        if not _wanted(j["title"]):
            continue
        if need_location and j["location"] and not INDIA_OR_REMOTE.search(j["location"]):
            continue
        out.append(j)
    return out


# 1. Google Jobs through python-jobspy -------------------------------------------------------------------
def google_jobs(places=None, term=PM_QUERY, limit=None):
    out = []
    try:
        from jobspy import scrape_jobs
    except Exception as e:
        _warn("google_jobs import", e); return out
    for place in (places or CITIES + ["remote"]):
        q = f"{term} jobs in {place} since yesterday" if place != "remote" else f"{term} jobs remote since yesterday"
        try:
            df = scrape_jobs(site_name=["google"], google_search_term=q, location="India" if place != "remote" else "",
                             results_wanted=limit or sources.JOB_LIMIT, hours_old=48, country_indeed="India", verbose=0)
        except Exception as e:
            _warn(f"google_jobs {place}", e); continue
        if df is None or len(df) == 0:
            print(f"[info] google_jobs {place}: empty result", file=sys.stderr)
        for r in df.where(df.notna(), None).to_dict("records"):
            out.append(job("Google Jobs", r.get("title"), r.get("company"), r.get("location") or place, str(r.get("date_posted") or ""),
                           r.get("job_url"), r.get("job_url_direct"), r.get("description")))
        time.sleep(random.uniform(1, 3))
    return _keep(out)


# 2. Public JSON feeds ---------------------------------------------------------------------------------------
def remotive_search():
    try:
        d = _get("https://remotive.com/api/remote-jobs?category=product&limit=200").json()
        return _keep([job("Remotive", j.get("title"), j.get("company_name"), j.get("candidate_required_location"), j.get("publication_date"),
                          j.get("url"), j.get("url"), strip_html(j.get("description"))) for j in d.get("jobs", [])])
    except Exception as e:
        _warn("remotive", e); return []


def remoteok_pm():
    try:
        d = _get("https://remoteok.com/api?tag=product").json()
        return _keep([job("RemoteOK", j.get("position"), j.get("company"), j.get("location") or "Remote", j.get("date"),
                          j.get("url"), j.get("apply_url") or j.get("url"), strip_html(j.get("description")))
                      for j in d if isinstance(j, dict) and j.get("position")])
    except Exception as e:
        _warn("remoteok", e); return []


def arbeitnow():
    out = []
    try:
        for p in (1, 2, 3):
            d = _get(f"https://www.arbeitnow.com/api/job-board-api?page={p}").json()
            for j in d.get("data", []):
                loc = "Remote" if j.get("remote") else j.get("location")
                out.append(job("Arbeitnow", j.get("title"), j.get("company_name"), loc, j.get("created_at"), j.get("url"), j.get("url"),
                               strip_html(j.get("description"))))
    except Exception as e:
        _warn("arbeitnow", e)
    return _keep(out)


def himalayas():
    out = []
    try:
        for off in (0, 20, 40, 60):
            d = _get(f"https://himalayas.app/jobs/api?limit=20&offset={off}").json()
            for j in d.get("jobs", []):
                loc = ", ".join(j.get("locationRestrictions") or []) or "Remote (worldwide)"
                out.append(job("Himalayas", j.get("title"), j.get("companyName"), loc, j.get("pubDate"), j.get("applicationLink") or j.get("guid"),
                               j.get("applicationLink") or j.get("guid"), strip_html(j.get("description") or j.get("excerpt"))))
        d = _get("https://himalayas.app/jobs/api/search?q=product%20manager&sort=recent").json()
        print(f"[info] himalayas search keys={list(d)[:6]} n={len(d.get('jobs', []))}", file=sys.stderr)
        for j in d.get("jobs", []):
            loc = ", ".join(x.get("name", x) if isinstance(x, dict) else str(x) for x in (j.get("locationRestrictions") or [])) or "Remote (worldwide)"
            out.append(job("Himalayas", j.get("title"), j.get("companyName"), loc, j.get("pubDate"), j.get("applicationLink") or j.get("guid"),
                           j.get("applicationLink") or j.get("guid"), strip_html(j.get("description") or j.get("excerpt"))))
    except Exception as e:
        _warn("himalayas", e)
    return _keep(out)


def jobicy():
    out = []
    try:
        for geo in ("india", "apac", ""):
            url = f"https://jobicy.com/api/v2/remote-jobs?count=50&tag=product%20manager" + (f"&geo={geo}" if geo else "")
            d = _get(url).json()
            for j in d.get("jobs", []):
                out.append(job("Jobicy", j.get("jobTitle"), j.get("companyName"), j.get("jobGeo"), j.get("pubDate"), j.get("url"), j.get("url"),
                               strip_html(j.get("jobDescription") or j.get("jobExcerpt"))))
    except Exception as e:
        _warn("jobicy", e)
    return _keep(out)


def hn_who_is_hiring(months=2):
    """Monthly HN thread via Algolia, product roles only (India/remote mentioned or no location given)."""
    out = []
    try:
        d = _get("https://hn.algolia.com/api/v1/search_by_date?query=%22Ask%20HN%3A%20Who%20is%20hiring%22&tags=story,author_whoishiring&hitsPerPage=4").json()
        hits = [h for h in d.get("hits", []) if "who is hiring" in (h.get("title") or "").lower()][:months]
        for h in hits:
            t = _get(f"https://hn.algolia.com/api/v1/items/{h['objectID']}", timeout=60).json()
            for c in t.get("children", []):
                text = strip_html((c.get("text") or "").replace("<p>", " \n "))
                head = text[:250]
                if not text or not re.search(r"product (manager|owner|lead|head)|head of product|\bCPO\b", head, re.I):
                    continue
                if not INDIA_OR_REMOTE.search(head):
                    continue
                parts = [x.strip() for x in head.split("|")]
                title = next((x for x in parts if ROLE_RE.search(x)), head[:100])
                out.append(job("HN Who is hiring", title, parts[0][:60], next((x for x in parts if INDIA_OR_REMOTE.search(x)), ""), c.get("created_at"),
                               f"https://news.ycombinator.com/item?id={c.get('id')}", "", text))
    except Exception as e:
        _warn("hn_who_is_hiring", e)
    return out


# 3. India boards (public endpoints only; each is probed, failure => []) ----------------------------------------
def foundit():
    out = []
    try:
        d = _get("https://www.foundit.in/middleware/jobsearch?start=0&limit=50&query=product+manager&sort=1&quickApplyJobs=false",
                 headers={**HDR, "Referer": "https://www.foundit.in/search/product-manager-jobs"}).json()
        for j in d.get("jobSearchResponse", {}).get("data", []):
            out.append(job("foundit", j.get("title"), j.get("companyName"), j.get("locations") if isinstance(j.get("locations"), str) else ", ".join(
                (x.get("city") if isinstance(x, dict) else str(x)) for x in (j.get("locations") or [])), j.get("postedAt") or j.get("updatedAt"),
                "https://www.foundit.in" + str(j.get("seoJdUrl") or ""), "", strip_html(j.get("summary") or "")))
    except Exception as e:
        _warn("foundit", e)
    return _keep(out, need_location=False)


def hirist():
    out = []
    try:
        d = _get("https://gladiator.hirist.tech/job/search?query=product%20manager&page=0&size=40",
                 headers={**HDR, "Referer": "https://www.hirist.tech/"}).json()
        for j in (d.get("jobs") or d.get("data") or []):
            out.append(job("Hirist", j.get("title") or j.get("designation"), j.get("companyName") or j.get("company"),
                           ", ".join(l.get("name", "") if isinstance(l, dict) else str(l) for l in (j.get("locations") or [])),
                           j.get("createdTimeMs") or j.get("createdAt"), f"https://www.hirist.tech/j/{j.get('id')}", ""))
    except Exception as e:
        _warn("hirist", e)
    return _keep(out, need_location=False)


def cutshort():
    out = []
    try:
        r = _get("https://cutshort.io/jobs/product-manager-jobs", headers={**HDR, "Accept": "text/html"})
        print(f"[info] cutshort status={r.status_code} len={len(r.text)}", file=sys.stderr)
        for m in set(re.findall(r'href="(/job/[^"]+)"[^>]*>([^<]{5,120})<', r.text)):
            out.append(job("Cutshort", m[1].strip(), "", "India", "", "https://cutshort.io" + m[0], ""))
    except Exception as e:
        _warn("cutshort", e)
    return _keep(out, need_location=False)


def instahyre():
    """Instahyre's search API wants a login session; try the public candidates, give up quietly."""
    out = []
    for url in ("https://www.instahyre.com/api/v1/job_search?title=product%20manager&limit=50",
                "https://www.instahyre.com/api/v1/opportunity?title=product%20manager&limit=50",
                "https://www.instahyre.com/search-jobs/?q=product+manager"):
        try:
            r = requests.get(url, headers=HDR, timeout=25)
            print(f"[info] instahyre {url[-50:]} status={r.status_code}", file=sys.stderr)
            if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
                continue
            d = r.json()
            for j in (d.get("objects") or d.get("results") or []):
                out.append(job("Instahyre", j.get("title"), (j.get("employer") or {}).get("company_name"), j.get("locations"),
                               j.get("created_on"), j.get("public_url") or "", ""))
            if out:
                break
        except Exception as e:
            _warn("instahyre", e)
    return _keep(out, need_location=False)


def iimjobs_free():
    out = []
    try:
        r = _get("https://www.iimjobs.com/k/product-manager-jobs", headers={**HDR, "Accept": "text/html"})
        print(f"[info] iimjobs status={r.status_code} len={len(r.text)}", file=sys.stderr)
        for m in set(re.findall(r'href="(/j/[^"]+)"[^>]*>\s*([^<]{5,140})<', r.text)):
            out.append(job("iimjobs", m[1].strip(), "", "India", "", "https://www.iimjobs.com" + m[0], ""))
    except Exception as e:
        _warn("iimjobs", e)
    return _keep(out, need_location=False)


def wellfound():
    """Wellfound sits behind DataDome (captcha); we don't bypass it. Probe only, normally returns []."""
    return []


SOURCES = [("google_jobs", google_jobs), ("remotive", remotive_search), ("remoteok", remoteok_pm), ("arbeitnow", arbeitnow),
           ("himalayas", himalayas), ("jobicy", jobicy), ("hn_who_is_hiring", hn_who_is_hiring), ("foundit", foundit),
           ("hirist", hirist), ("cutshort", cutshort), ("instahyre", instahyre), ("iimjobs", iimjobs_free)]


def collect():
    """All extra sources; never raises."""
    out = []
    for name, fn in SOURCES:
        try:
            out += fn()
        except Exception as e:
            _warn(name, e)
    return out
