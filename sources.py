"""Job sources beyond LinkedIn posts: LinkedIn Jobs, Naukri, Indeed, iimjobs, Instahyre (via Apify),
company career pages (Greenhouse / Lever / Ashby boards and plain careers URLs in companies.txt), and X.

Every source yields normalized job dicts:
  {source, title, company, company_url, location, posted, url, apply_url, desc, exp}
tracker.py filters them with roles.py and writes them to the same sheet. No GPT here."""
import os, re, sys
from datetime import datetime, timezone

import requests
from apify_client import ApifyClient

from roles import ROLE_RE, PHARMA_RE, excluded

JOB_LIMIT = int(os.getenv("JOB_LIMIT", "25"))           # results per board per search (caps cost)
REMOTE_TOO = os.getenv("JOB_REMOTE", "true").lower() == "true"
COST = {"usd": 0.0}                                    # Apify cost of the job sources this run
STATS = {"fetched": 0}

# titles that look like a role match but are really marketing/sales/brand jobs
NONROLE_RE = re.compile(r"\b(marketing|sales|brand|merchandis|supply chain|procurement|recruit|payroll|accountant)\b", re.I)
STRICT_PM_RE = re.compile(r"product manage|product owner|\bPM-?2\b|product lead|head of product|group product", re.I)
INDIA_RE = re.compile(r"india|bengaluru|bangalore|mumbai|delhi|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata"
                      r"|ahmedabad|jaipur|kochi|chandigarh|indore|remote|anywhere|work from home|hybrid", re.I)


def g(d, *path, default=""):
    for p in path:
        if isinstance(d, list):
            d = d[0] if d else None
        if not isinstance(d, dict):
            return default
        d = d.get(p)
    return default if d is None else d


def lines(path):
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, path), encoding="utf-8") as f:
            return [l.strip() for l in f if l.strip() and not l.lstrip().startswith("#")]
    except FileNotFoundError:
        return []


def iso(ts):
    """Accept ISO strings, epoch seconds or epoch milliseconds."""
    if isinstance(ts, (int, float)) and ts:
        ts = ts / 1000 if ts > 1e11 else ts
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(ts or "")


def job(source, title, company="", location="", posted="", url="", apply_url="", desc="", exp="", company_url=""):
    return {"source": source, "title": str(title or "").strip(), "company": str(company or "").strip(),
            "company_url": company_url or "", "location": str(location or "").strip(), "posted": iso(posted),
            "url": url or apply_url, "apply_url": apply_url or url, "desc": str(desc or ""), "exp": str(exp or "")}


# ---- Apify job boards -------------------------------------------------------------------------------
def run_actor(actor, run_input):
    client = ApifyClient(os.environ["APIFY_TOKEN"])
    try:
        run = client.actor(actor).call(run_input=run_input)
    except Exception as e:
        print(f"[warn] {actor} failed: {e}", file=sys.stderr)
        return []
    usd = getattr(run, "usage_total_usd", None)
    if usd is None and isinstance(run, dict):
        usd = run.get("usageTotalUsd")
    COST["usd"] += float(usd or 0)
    ds = getattr(run, "default_dataset_id", None) or run["defaultDatasetId"]
    return list(client.dataset(ds).iterate_items())


def linkedin_jobs(title, location):
    out = []
    for r in run_actor("valig/linkedin-jobs-scraper", {"keywords": title, "location": location,
                                                         "datePosted": "r86400", "limit": JOB_LIMIT}):
        out.append(job("LinkedIn Jobs", r.get("title"), r.get("companyName"), r.get("location"), r.get("postedDate"),
                       r.get("url"), r.get("applyUrl"), r.get("description"), r.get("experienceLevel"),
                       r.get("companyUrl")))
    return out


def naukri(title, location):
    out = []
    for r in run_actor("valig/naukri-jobs-scraper", {"keywords": title, "location": location,
                                                       "jobAge": "1", "limit": JOB_LIMIT}):
        locs = ", ".join(l.get("label", "") for l in (r.get("locations") or []) if isinstance(l, dict))
        out.append(job("Naukri", r.get("title"), g(r, "company", "name"), locs, r.get("createdDate"), r.get("url"),
                       "", g(r, "description", "full"), g(r, "experience", "text"), g(r, "company", "websiteUrl")))
    return out


def indeed(title, location):
    out = []
    for r in run_actor("valig/indeed-jobs-scraper", {"country": "in", "title": title, "location": location,
                                                       "datePosted": "1", "limit": JOB_LIMIT}):
        loc = ", ".join(x for x in (g(r, "location", "city"), g(r, "location", "countryCode")) if x)
        out.append(job("Indeed", r.get("title"), g(r, "employer", "name"), loc, r.get("datePublished"),
                       r.get("url"), r.get("jobUrl"), g(r, "description", "text"), "", g(r, "employer", "companyPageUrl")))
    return out


def iimjobs(titles):
    out = []
    for r in run_actor("data_daemon/iimjobs-jobs-scraper", {"queries": titles, "postedWithinDays": 2,
                                                              "maxJobsPerQuery": JOB_LIMIT, "maxJobs": min(JOB_LIMIT, 30),
                                                              "includeDescription": True}):
        exp = f"{r.get('experienceMinYears', '')}-{r.get('experienceMaxYears', '')} yrs"
        out.append(job("iimjobs", r.get("title"), g(r, "company", "name"), ", ".join(r.get("locations") or []),
                       r.get("postedAt"), r.get("url"), "", r.get("description") or g(r, "company", "about"), exp,
                       g(r, "company", "domain")))
    return out


def instahyre(titles):
    out = []
    for r in run_actor("getascraper/instahyre-jobs-scraper", {"keywords": titles, "maxItems": 40,
                                                                "includeDetails": False}):
        locs = r.get("locations") or r.get("location") or ""
        locs = ", ".join(locs) if isinstance(locs, list) else str(locs)
        out.append(job("Instahyre", r.get("title") or r.get("jobTitle"),
                       g(r, "company", "name") or r.get("companyName") or r.get("company"), locs,
                       r.get("postedAt") or r.get("datePosted"), r.get("url") or r.get("jobUrl"),
                       r.get("applyUrl") or r.get("applyURL"), r.get("description"), r.get("experience", "")))
    return out


# ---- Free scraping library (python-jobspy): LinkedIn, Indeed, Naukri with no Apify cost ---------------------
def jobspy_search(site, title, place):
    """Search one board with python-jobspy. Returns [] on any failure (blocked, rate-limited, offline)."""
    try:
        from jobspy import scrape_jobs
        df = scrape_jobs(site_name=[site], search_term=title, location="India", is_remote=(place == "Remote"),
                         results_wanted=JOB_LIMIT, hours_old=24, country_indeed="India", verbose=0,
                         linkedin_fetch_description=False)
    except Exception as e:
        print(f"[warn] jobspy {site} {title!r}: {str(e)[:120]}", file=sys.stderr)
        return []
    out = []
    for r in df.where(df.notna(), None).to_dict("records"):
        out.append(job({"linkedin": "LinkedIn Jobs", "indeed": "Indeed", "naukri": "Naukri"}[site], r.get("title"),
                       r.get("company"), r.get("location"), str(r.get("date_posted") or ""), r.get("job_url"),
                       r.get("job_url_direct"), r.get("description"), r.get("job_level") or "", r.get("company_url")))
    return out


# ---- X (Twitter): optional, the Apify actor is capped on the free plan -----------------------------------------
def x_posts(query):
    out = []
    for r in run_actor("codeperfection/x-twitter-scraper", {"searchTerms": [query], "sort": "Latest",
                                                              "maxTweets": JOB_LIMIT}):
        text = r.get("text") or ""
        out.append(job("X post", text.split("\n")[0][:140], g(r, "author", "name"), "", r.get("created_at"),
                       r.get("url") or r.get("twitter_url"), "", text, "", g(r, "author", "url")))
    return out


# ---- Company career pages ---------------------------------------------------------------------------------
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; job-tracker)"}


def get_json(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=25)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def strip_html(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def greenhouse(token):
    d = get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true") or {}
    return [job(f"Careers: {token}", j.get("title"), token, g(j, "location", "name"), j.get("updated_at"),
                j.get("absolute_url"), j.get("absolute_url"), strip_html(j.get("content"))) for j in d.get("jobs", [])]


def lever(token):
    d = get_json(f"https://api.lever.co/v0/postings/{token}?mode=json") or []
    return [job(f"Careers: {token}", j.get("text"), token, g(j, "categories", "location"), j.get("createdAt"),
                j.get("hostedUrl"), j.get("applyUrl"), j.get("descriptionPlain")) for j in d if isinstance(j, dict)]


def ashby(token):
    d = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{token}") or {}
    return [job(f"Careers: {token}", j.get("title"), token,
                j.get("location") or ("Remote" if j.get("isRemote") else ""), j.get("publishedAt"),
                j.get("jobUrl"), j.get("applyUrl"), j.get("descriptionPlain")) for j in d.get("jobs", [])]


def careers_page(url):
    """Plain careers page: collect links whose text looks like a role we want. Static HTML only."""
    try:
        html = requests.get(url, headers=HEADERS, timeout=25).text
    except Exception:
        return []
    from urllib.parse import urljoin, urlparse
    host = urlparse(url).netloc.replace("www.", "")
    out, seen = [], set()
    for href, text in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
        t = strip_html(text)
        if 8 <= len(t) <= 120 and ROLE_RE.search(t):
            link = urljoin(url, href)
            if link not in seen:
                seen.add(link)
                out.append(job(f"Careers: {host}", t, host, "", "", link, link))
    return out


def company_jobs():
    out = []
    for l in lines("companies.txt"):
        kind, _, val = l.partition(":")
        try:
            if kind == "greenhouse": out += greenhouse(val)
            elif kind == "lever": out += lever(val)
            elif kind == "ashby": out += ashby(val)
            elif kind in ("url", "http", "https"): out += careers_page(val if kind == "url" else l)
        except Exception as e:
            print(f"[warn] careers {l!r}: {e}", file=sys.stderr)
    return out


# ---- Entry point + filter ------------------------------------------------------------------------------------
def collect_jobs():
    """JOB_BACKEND=jobspy (default, free): scrape with python-jobspy; a board that keeps returning nothing
    (blocked / rate-limited) is switched to its paid Apify actor for the rest of the run (APIFY_FALLBACK).
    JOB_BACKEND=apify: Apify only. JOB_BACKEND=both: jobspy plus Apify."""
    import random, time
    titles = lines("job_titles.txt")
    backend = os.getenv("JOB_BACKEND", "jobspy").lower()
    fallback = os.getenv("APIFY_FALLBACK", "true").lower() == "true"
    jobs, blocked, fails = [], set(), {}
    apify_fn = {"linkedin": linkedin_jobs, "indeed": indeed, "naukri": naukri}
    if os.getenv("ENABLE_JOB_BOARDS", "true").lower() == "true":
        for t in titles:
            for site in ("linkedin", "indeed", "naukri"):
                places = ["India"] + (["Remote"] if REMOTE_TOO and site != "naukri" else [])
                for place in places:
                    got = []
                    if backend in ("jobspy", "both") and site not in blocked:
                        got = jobspy_search(site, t, place)
                        jobs += got
                        fails[site] = 0 if got else fails.get(site, 0) + 1
                        if fails[site] >= 3:
                            blocked.add(site)
                            print(f"[info] {site}: 3 empty searches in a row via jobspy -> "
                                  f"{'using Apify' if fallback else 'skipping it'} from now on", file=sys.stderr)
                        time.sleep(random.uniform(1.5, 4))
                    use_apify = backend == "apify" or backend == "both" or (site in blocked and fallback)
                    if use_apify and not got:
                        jobs += apify_fn[site](t, "Remote" if place == "Remote" else "India")
        if os.getenv("ENABLE_PAID_BOARDS", "true").lower() == "true":   # no free library for these two
            jobs += iimjobs(titles)
            jobs += instahyre(titles)
    if os.getenv("ENABLE_CAREER_PAGES", "true").lower() == "true":
        jobs += company_jobs()
    if os.getenv("ENABLE_X", "false").lower() == "true":
        for q in lines("x_queries.txt"):
            jobs += x_posts(q)
    STATS["fetched"] = len(jobs)
    return jobs


def keep_job(j, any_location=False):
    title = j["title"]
    head = f"{title} {j['company']}"
    if not title or not ROLE_RE.search(title) or excluded(title):
        return False
    if NONROLE_RE.search(title) and not STRICT_PM_RE.search(title):
        return False
    if PHARMA_RE.search(f"{head} {j['desc'][:800]}"):
        return False
    if j["source"].startswith(("Careers:", "X post")) and not any_location:
        loc = f"{j['location']} {title}"
        if j["source"].startswith("Careers:") and not (INDIA_RE.search(loc) or not j["location"]):
            return False
    return True


def probe():
    """Manual check (probe.yml): which free sources work from this machine, and which company boards exist."""
    for site in ("linkedin", "indeed", "naukri"):
        r = jobspy_search(site, "product manager", "India")
        print(f"jobspy {site}: {len(r)} jobs" + (f"  e.g. {r[0]['title']} @ {r[0]['company']}" if r else "  (blocked or empty)"))
    for l in lines("companies.txt"):
        kind, _, val = l.partition(":")
        fn = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}.get(kind)
        if fn:
            r = fn(val)
            print(f"{l}: {len(r)} jobs, {sum(1 for j in r if keep_job(j))} matching")
        elif kind == "url":
            r = careers_page(val)
            print(f"{l}: {len(r)} role links found")


if __name__ == "__main__":
    probe()
