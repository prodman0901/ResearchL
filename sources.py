"""Job sources beyond LinkedIn posts: LinkedIn Jobs, Naukri, Indeed, iimjobs, Instahyre (via Apify),
company career pages (Greenhouse / Lever / Ashby boards and plain careers URLs in companies.txt), and X.

Every source yields normalized job dicts:
  {source, title, company, company_url, location, posted, url, apply_url, desc, exp}
tracker.py filters them with roles.py and writes them to the same sheet. No GPT here."""
import json, os, re, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests
from apify_client import ApifyClient

from roles import too_senior, wrong_level, ROLE_RE, PHARMA_RE, blocked_company, excluded

JOB_LIMIT = int(os.getenv("JOB_LIMIT", "25"))           # results per board per search (caps cost)
REMOTE_TOO = os.getenv("JOB_REMOTE", "true").lower() == "true"
COST = {"usd": 0.0}                                    # Apify cost of the job sources this run
STATS = {"fetched": 0}

# titles that look like a role match but are really marketing/sales/brand jobs
NONROLE_RE = re.compile(r"\b(marketing|sales|brand|merchandis|supply chain|procurement|recruit|payroll|accountant)\b", re.I)
STRICT_PM_RE = re.compile(r"product manage|product owner|\bPM-?2\b|product lead|head of product|group product", re.I)
import india as _india
INDIA_RE = re.compile(r"(?:" + _india.INDIA_RE.pattern + r")|remote|anywhere|work from home|hybrid", re.I)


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


def _s(v):
    """Text only: pandas gives NaN (a float) for missing values."""
    return v.strip() if isinstance(v, str) else ""


def job(source, title, company="", location="", posted="", url="", apply_url="", desc="", exp="", company_url="", website=""):
    url, apply_url = _s(url), _s(apply_url)
    return {"source": source, "title": _s(title), "company": _s(company),
            "company_url": _s(company_url), "location": _s(location), "posted": iso(posted),
            "url": url or apply_url, "apply_url": apply_url or url, "desc": _s(desc), "exp": _s(exp),
            "website": _s(website)}


# ---- Apify job boards -------------------------------------------------------------------------------
APIFY_DEAD = {"v": False}      # set when Apify says credit/limit is exhausted: skip every later call, carry on with free sources


def run_actor(actor, run_input):
    if os.getenv("USE_APIFY", "false").lower() != "true":
        return []                                       # Apify is off everywhere unless USE_APIFY=true
    if os.getenv("APIFY_POSTS_ONLY", "true").lower() == "true" and actor != "harvestapi/linkedin-post-search":
        return []                                       # Apify is used only for LinkedIn post search (tracker.fetch); job boards use the free sources
    if APIFY_DEAD["v"] or not os.getenv("APIFY_TOKEN"):
        return []
    client = ApifyClient(os.environ["APIFY_TOKEN"])
    try:
        run = client.actor(actor).call(run_input=run_input)
    except Exception as e:
        print(f"[warn] {actor} failed: {e}", file=sys.stderr)
        if re.search(r"credit|limit|usage|402|403|payment|exceed|quota|insufficient", str(e), re.I):
            APIFY_DEAD["v"] = True
            print("[warn] Apify credit/limit exhausted: skipping Apify for the rest of this run; free sources continue", file=sys.stderr)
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
                       "", g(r, "description", "full"), g(r, "experience", "text"), "", g(r, "company", "websiteUrl")))
    return out


def indeed(title, location):
    out = []
    for r in run_actor("valig/indeed-jobs-scraper", {"country": "in", "title": title, "location": location,
                                                       "datePosted": "1", "limit": JOB_LIMIT}):
        loc = ", ".join(x for x in (g(r, "location", "city"), g(r, "location", "countryCode")) if x)
        out.append(job("Indeed", r.get("title"), g(r, "employer", "name"), loc, r.get("datePublished"),
                       r.get("url"), r.get("jobUrl"), g(r, "description", "text"), "", g(r, "employer", "companyPageUrl"), g(r, "employer", "corporateWebsite")))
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


def shine(titles):
    """Shine (India): publishes the recruiter's own email on many postings."""
    out = []
    for r in run_actor("memo23/shine-jobs-scraper", {"keywords": titles[:8], "maxItems": min(JOB_LIMIT * 4, 100),
                                                       "postedWithinDays": 3, "sortBy": "newest", "requireContact": True}):
        desc = _s(r.get("jobDescription"))
        if r.get("recruiterEmail"):
            desc += f"\nRecruiter email: {r['recruiterEmail']}"
        out.append(job("Shine", r.get("jobTitle"), r.get("companyName"), ", ".join((r.get("locations") or [])[:3]),
                       r.get("postedDate"), r.get("jobUrl"), "", desc, r.get("experience", "")))
    return out


def gulftalent(titles):
    """GulfTalent (UAE, Saudi, Qatar, Kuwait, Bahrain, Oman)."""
    out = []
    for t in titles[:6]:
        for r in run_actor("blackfalcondata/gulftalent-scraper", {"query": t, "maxResults": 15, "includeDetails": True,
                                                                    "maxAgeMinutes": 60 * 24 * 3}):
            out.append(job("GulfTalent", r.get("title"), r.get("company"), r.get("location"), r.get("postedAt"),
                           r.get("canonicalUrl"), r.get("applyUrl"), r.get("descriptionText") or r.get("description"),
                           r.get("yearsOfExperience") or "", "", r.get("companyWebsite")))
    return out


def bayt(titles):
    """Bayt (Middle East and international). Needs a paid Apify plan for descriptions and contacts."""
    out = []
    for t in titles[:4]:
        for r in run_actor("memo23/bayt-scraper", {"searchJobKeyword": t, "searchCountryRegion": "international",
                                                    "searchPostedWithin": "past_7_days", "searchSortBy": "date",
                                                    "maxItems": 15, "includeListingDetails": True}):
            emails = (r.get("contacts") or {}).get("emails") or []
            desc = _s(r.get("descriptionText")) + (f"\nContact email: {', '.join(emails)}" if emails else "")
            out.append(job("Bayt", r.get("title"), r.get("companyName"),
                           ", ".join(x for x in (r.get("locationCity"), r.get("locationCountry")) if x),
                           r.get("datePosted"), r.get("url"), r.get("applyUrl"), desc, r.get("yearsOfExperience") or ""))
    return out


def instahyre(titles):
    out = []
    for r in run_actor("getascraper/instahyre-jobs-scraper", {"keywords": titles[:10], "maxItems": 40,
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
                       r.get("job_url_direct"), r.get("description"), r.get("job_level") or "", r.get("company_url"), r.get("company_url_direct")))
    return out


def bayt_free(titles):
    """Bayt (Middle East) through python-jobspy: free, replaces the paid Apify actor."""
    out = []
    try:
        from jobspy import scrape_jobs
    except Exception:
        return out
    for t in titles[:3]:
        try:
            df = scrape_jobs(site_name=["bayt"], search_term=t, results_wanted=JOB_LIMIT, verbose=0)
        except Exception as e:
            print(f"[warn] jobspy bayt {t!r}: {str(e)[:120]}", file=sys.stderr)
            continue
        for r in df.where(df.notna(), None).to_dict("records"):
            out.append(job("Bayt", r.get("title"), r.get("company"), r.get("location"), str(r.get("date_posted") or ""),
                           r.get("job_url"), r.get("job_url_direct"), r.get("description"), "", r.get("company_url"), r.get("company_url_direct")))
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


def greenhouse(token, name=""):
    d = get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true") or {}
    return [job(f"Careers: {name or token}", j.get("title"), name or token, g(j, "location", "name"), j.get("updated_at"),
                j.get("absolute_url"), j.get("absolute_url"), strip_html(j.get("content"))) for j in d.get("jobs", [])]


def lever(token, name=""):
    d = get_json(f"https://api.lever.co/v0/postings/{token}?mode=json") or []
    return [job(f"Careers: {name or token}", j.get("text"), name or token, g(j, "categories", "location"), j.get("createdAt"),
                j.get("hostedUrl"), j.get("applyUrl"), j.get("descriptionPlain")) for j in d if isinstance(j, dict)]


def ashby(token, name=""):
    d = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{token}") or {}
    return [job(f"Careers: {name or token}", j.get("title"), name or token,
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



# ---- Official / public APIs ------------------------------------------------------------------------------------
def remotive():
    """Remotive public API (remote jobs, product category)."""
    d = get_json("https://remotive.com/api/remote-jobs?category=product") or {}
    return [job("Remotive", j.get("title"), j.get("company_name"), j.get("candidate_required_location"),
                j.get("publication_date"), j.get("url"), j.get("url"), strip_html(j.get("description"))) for j in d.get("jobs", [])]


def remoteok():
    """RemoteOK public JSON feed."""
    d = get_json("https://remoteok.com/api") or []
    return [job("RemoteOK", j.get("position"), j.get("company"), j.get("location") or "Remote", j.get("date"),
                j.get("url"), j.get("apply_url") or j.get("url"), strip_html(j.get("description")))
            for j in d if isinstance(j, dict) and j.get("position")]


def hn_hiring():
    """Hacker News 'Ask HN: Who is hiring?' (official Algolia API): latest monthly thread, one job per comment."""
    d = get_json("https://hn.algolia.com/api/v1/search_by_date?query=%22Ask%20HN%3A%20Who%20is%20hiring%22"
                 "&tags=story,author_whoishiring&hitsPerPage=1") or {}
    hits = d.get("hits") or []
    if not hits:
        return []
    thread = get_json(f"https://hn.algolia.com/api/v1/items/{hits[0]['objectID']}") or {}
    out = []
    for c in thread.get("children", []):
        text = strip_html((c.get("text") or "").replace("<p>", " \n "))
        head = text[:200]
        if text and ROLE_RE.search(head):
            title = head.split("|")[1].strip() if head.count("|") >= 2 else head[:100]
            out.append(job("HN Who is hiring", title, head.split("|")[0].strip()[:60], "", c.get("created_at"),
                           f"https://news.ycombinator.com/item?id={c.get('id')}", "", text))
    return out


def adzuna(title):
    """Adzuna official API (India). Needs free ADZUNA_APP_ID / ADZUNA_APP_KEY from developer.adzuna.com."""
    i, k = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not (i and k):
        return []
    from urllib.parse import quote
    d = get_json(f"https://api.adzuna.com/v1/api/jobs/in/search/1?app_id={i}&app_key={k}&what={quote(title)}"
                 f"&results_per_page={JOB_LIMIT}&max_days_old=1&content-type=application/json") or {}
    return [job("Adzuna", j.get("title"), g(j, "company", "display_name"), g(j, "location", "display_name"),
                j.get("created"), j.get("redirect_url"), j.get("redirect_url"), j.get("description")) for j in d.get("results", [])]


def jooble(title):
    """Jooble official API. Needs a free JOOBLE_KEY from jooble.org/api/about."""
    key = os.getenv("JOOBLE_KEY")
    if not key:
        return []
    try:
        d = requests.post(f"https://jooble.org/api/{key}", json={"keywords": title, "location": "India", "page": 1},
                          timeout=25).json()
    except Exception:
        return []
    return [job("Jooble", j.get("title"), j.get("company"), j.get("location"), j.get("updated"), j.get("link"),
                j.get("link"), strip_html(j.get("snippet"))) for j in d.get("jobs", [])]


# ---- Auto-discovery of company career boards (Greenhouse / Lever / Ashby public APIs) -----------------------------------
SUFFIX_RE = re.compile(r"\b(pvt|private|ltd|limited|llp|inc|llc|corp|corporation)\b\.?", re.I)   # legal suffixes only
BOARD_URLS = {"greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs",
              "lever": "https://api.lever.co/v0/postings/{}?mode=json",
              "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}"}
BOARD_FNS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}


def slugs(name):
    base = SUFFIX_RE.sub(" ", re.sub(r"[^\w\s.&-]", " ", name.lower())).strip()
    parts = [p for p in re.split(r"[\s.&-]+", base) if p]
    if not parts:
        return []
    out = ["".join(parts)]
    if len(parts) > 1:
        out.append("-".join(parts))
    return list(dict.fromkeys(out))


def find_board(name):
    for slug in slugs(name):
        for ats, url in BOARD_URLS.items():
            d = get_json(url.format(slug))
            ok = (isinstance(d, dict) and d.get("jobs")) if ats != "lever" else (isinstance(d, list) and d)
            if ok:
                return name, ats, slug
    return name, "", ""


def discovered_board_jobs(spreadsheet, names):
    """Look up boards for company names we haven't checked yet (remembered in the 'boards' tab), then fetch
    every known board. Needs no company list from you: names come from seed_companies.txt and from today's jobs."""
    if spreadsheet is None:
        return []
    try:
        tab = spreadsheet.worksheet("boards")
    except Exception:
        tab = spreadsheet.add_worksheet("boards", 2000, 4)
        tab.update(range_name="A1", values=[["company", "ats", "token", "checked"]])
    rows = tab.get_all_values()[1:]
    known = {r[0].lower(): (r[1], r[2]) for r in rows if r and r[0]}
    seen, todo = set(), []
    for n in names:
        k = n.strip().lower()
        if k and k not in known and k not in seen and len(k) > 2:
            seen.add(k); todo.append(n.strip())
    todo = todo[:int(os.getenv("DISCOVER_MAX", "200"))]
    if todo:
        with ThreadPoolExecutor(8) as ex:
            found = list(ex.map(find_board, todo))
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        tab.append_rows([[n, a, t, today] for n, a, t in found], value_input_option="RAW")
        for n, a, t in found:
            known[n.lower()] = (a, t)
        print(f"Boards: checked {len(todo)} new companies, {sum(1 for _, a, _ in found if a)} have an official board")
    boards = [(n, a, t) for n, (a, t) in known.items() if a]
    # the display name is the real company name (first seen casing is not kept, so title-case it)
    def fetch(b):
        n, a, t = b
        try:
            return BOARD_FNS[a](t, n.title())
        except Exception:
            return []
    with ThreadPoolExecutor(8) as ex:
        return [j for jobs in ex.map(fetch, boards) for j in jobs]


# ---- Finding an email: LinkedIn descriptions + the company's own published hiring addresses ----------------------------------
EMAIL_ANY = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
HIRING_LOCALS = {"careers", "career", "jobs", "job", "hr", "hiring", "talent", "recruitment", "recruiter", "recruiting",
                 "recruit", "people", "join", "joinus", "work", "workwithus", "apply", "resume", "resumes", "cv",
                 "talentacquisition", "ta", "humanresources", "peopleops", "jobsindia", "careersindia", "hrindia",
                 "hrteam", "hrd", "hrhead", "hrmanager", "hrdept", "humanresource", "recruitments", "talentteam", "careersteam", "hiringteam", "peopleteam", "jobsteam", "joinourteam",
                 "product", "products", "productteam", "productmanagement", "pm", "cpo", "headofproduct", "productjobs", "productcareers"}   # HR / careers / recruiting inboxes, plus product leadership; never support, info, sales or help
CONTACT_PAGES = ["", "/careers", "/jobs", "/contact", "/contact-us", "/about", "/about-us", "/join-us", "/company/careers", "/careers/", "/work-with-us", "/join", "/team", "/leadership", "/company", "/about/careers"]
THIRD_PARTY = re.compile(r"(gmail|yahoo|outlook|hotmail|example|sentry|wixpress|godaddy|domain)\.", re.I)
LINKEDIN_DESC_MAX = int(os.getenv("LINKEDIN_DESC_MAX", "60"))        # LinkedIn pages fetched per run
COMPANY_LOOKUP_MAX = int(os.getenv("COMPANY_LOOKUP_MAX", "120"))     # new companies looked up per run


def page(url, timeout=7):
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        return r.text if r.status_code == 200 and "text" in r.headers.get("content-type", "text") else ""
    except Exception:
        return ""


def deobfuscate(t):
    t = re.sub(r"\s*[\[(]\s*at\s*[\])]\s*", "@", t, flags=re.I)
    return re.sub(r"\s*[\[(]\s*dot\s*[\])]\s*", ".", t, flags=re.I)


def fetch_linkedin_descriptions(jobs):
    """Fill in missing descriptions for the LinkedIn jobs that already passed the filters (public guest page).
    Slow and rate-limited, so capped; stops at the first block."""
    import random, time
    n = 0
    for j in jobs:
        if n >= LINKEDIN_DESC_MAX:
            break
        if j["source"] != "LinkedIn Jobs" or j["desc"]:
            continue
        m = re.search(r"(\d{7,})(?:\?.*)?$", j["url"] or "")
        if not m:
            continue
        try:
            r = requests.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}",
                             headers=HEADERS, timeout=15)
        except Exception:
            break
        if r.status_code in (429, 999):
            print("[info] LinkedIn description fetch rate-limited; stopping", file=sys.stderr)
            break
        n += 1
        mm = re.search(r'show-more-less-html__markup[^>]*>(.*?)</div>', r.text, re.S)
        if r.status_code == 200 and mm:
            j["desc"] = strip_html(mm.group(1).replace("<br>", " \n "))
        time.sleep(random.uniform(1.0, 2.5))
    return n


JOB_HOSTS = ("linkedin.", "naukri.", "indeed.", "iimjobs.", "instahyre.", "glassdoor.", "google.", "greenhouse.io", "lever.co",
             "ashbyhq.com", "workable.com", "myworkdayjobs.com", "smartrecruiters.com", "bamboohr.com", "zohorecruit", "freshteam",
             "recruitee.com", "breezy.hr", "keka.com", "darwinbox", "icims.com", "taleo.net", "jobvite.com", "wellfound.", "angel.co")


def fetch_apply_pages(jobs):
    """Open external apply links (the company's own site or a careers page, not a job board) and look for hiring
    addresses. Fills j['desc'] with them and learns the company website when the apply page is the company's own."""
    from urllib.parse import urlparse
    todo = []
    for j in jobs:
        u = j.get("apply_url") or ""
        host = urlparse(u).netloc.lower()
        if not u or not host or any(h in host for h in ("linkedin.", "naukri.", "indeed.", "iimjobs.", "instahyre.")):
            continue
        if EMAIL_ANY.search(j["desc"][:3500]):
            continue
        todo.append((j, u, host))
    def look(item):
        j, u, host = item
        html = page(u, timeout=8)
        found = []
        for e in EMAIL_ANY.findall(deobfuscate(html)):
            e = e.lower().strip(".")
            local = e.partition("@")[0].replace(".", "").replace("-", "").replace("_", "")
            if local in HIRING_LOCALS and not THIRD_PARTY.search(e) and e not in found:
                found.append(e)
        return j, host, found
    n = 0
    with ThreadPoolExecutor(8) as ex:
        for j, host, found in ex.map(look, todo[:150]):
            if found:
                j["desc"] = (j["desc"] + "\nApply page contact: " + ", ".join(found[:2])).strip()
                n += 1
            if not j.get("website") and not any(h in host for h in JOB_HOSTS):
                j["website"] = re.sub(r"^(www|jobs|careers|career|apply|hire)\.", "", host)
    print(f"Apply pages opened: {len(todo[:150])}, {n} had a hiring address")
    return n


def domain_of(url):
    from urllib.parse import urlparse
    h = urlparse(url if "//" in url else "//" + url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def guess_domain(name, website=""):
    """The company's own domain: from the listing's website field, else a verified guess from its name."""
    d = domain_of(website) if website else ""
    if d and "linkedin." not in d and "naukri." not in d and "indeed." not in d:
        return d
    sl = slugs(name)
    words = re.findall(r"[a-z0-9]{4,}", SUFFIX_RE.sub(" ", name.lower())) or [""]
    for slug in list(dict.fromkeys(sl[:1] + ([re.sub(r"[^a-z0-9]", "", name.lower().split()[0])] if name.split() else []))):
        if len(slug) < 3:
            continue
        for tld in (".com", ".in", ".co.in", ".ai", ".io", ".co"):
            dom = slug + tld
            html = page("https://" + dom, timeout=6)
            if html and all(w in html.lower()[:30000] for w in words):
                return dom
    try:                                                        # no guess worked: the website listed on the company's App Store page
        import email_format
        return email_format.itunes_domain(name)[0]
    except Exception:
        return ""


def site_emails(domain):
    """Hiring-type addresses published on the company's own site (same domain only), best first."""
    found = []
    for p in CONTACT_PAGES:
        html = page(f"https://{domain}{p}") or page(f"https://www.{domain}{p}")
        for e in EMAIL_ANY.findall(deobfuscate(html)):
            e = e.lower().strip(".")
            local, _, d = e.partition("@")
            if (d == domain or d.endswith("." + domain)) and local.replace(".", "").replace("-", "").replace("_", "") in HIRING_LOCALS \
                    and not THIRD_PARTY.search(e) and e not in found:
                found.append(e)
        if len(found) >= 2:
            break
    return found[:3]


def company_contacts(spreadsheet, companies):
    """companies: list of (name, website). Returns {name.lower(): [emails]}. Results (including 'none found') are
    remembered in the 'company_contacts' tab so each company is only looked up once."""
    if spreadsheet is None:
        return {}
    try:
        tab = spreadsheet.worksheet("company_contacts")
    except Exception:
        tab = spreadsheet.add_worksheet("company_contacts", 3000, 4)
        tab.update(range_name="A1", values=[["company", "domain", "emails", "checked"]])
    allrows = tab.get_all_values()
    known = {r[0].lower(): [e for e in (r[2] if len(r) > 2 else "").split(",") if e] for r in allrows[1:] if r and r[0]}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=int(os.getenv("CONTACT_STALE_DAYS") or "30"))).strftime("%Y-%m-%d")      # no address found a month ago: look again (CONTACT_STALE_DAYS=-1: look at every "none" again)
    stale = [(n, r[0], r[1] if len(r) > 1 else "") for n, r in enumerate(allrows, start=1)
             if n > 1 and r and r[0] and not (len(r) > 2 and r[2].strip()) and len(r) > 3 and r[3] and r[3] < cutoff][:int(os.getenv("CONTACT_REFRESH_MAX", "40"))]
    todo, seen = [], set()
    for name, site in companies:
        k = (name or "").strip().lower()
        if k and k not in known and k not in seen and len(k) > 2:
            seen.add(k); todo.append((name.strip(), site))
    todo = todo[:COMPANY_LOOKUP_MAX]

    def look(item):
        name, site = item
        try:
            dom = guess_domain(name, site)
            return name, dom, site_emails(dom) if dom else []
        except Exception:
            return name, "", []
    if todo:
        with ThreadPoolExecutor(8) as ex:
            res = list(ex.map(look, todo))
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        tab.append_rows([[n, d, ", ".join(e), today] for n, d, e in res], value_input_option="RAW")
        for n, d, e in res:
            known[n.lower()] = e
        print(f"Company contacts: looked up {len(todo)} companies, {sum(1 for _, _, e in res if e)} published a hiring address")
    if stale:
        with ThreadPoolExecutor(8) as ex:
            again = list(ex.map(look, [(n, d) for _, n, d in stale]))
        ups = []
        for (row, _, _), (n, d, e) in zip(stale, again):
            ups.append({"range": f"B{row}:D{row}", "values": [[d or "", ", ".join(e), datetime.now(timezone.utc).strftime("%Y-%m-%d")]]})
            if e:
                known[n.lower()] = e
        tab.batch_update(ups, value_input_option="RAW")
        print(f"Company contacts: re-checked {len(stale)} companies with no address, {sum(1 for _, _, e in again if e)} now have one")
    try:                                              # contacts you imported from Apollo come first
        import contacts
        for k, e in contacts.book_emails(spreadsheet).items():
            known[k] = e + [x for x in known.get(k, []) if x not in e]
    except Exception as ex:
        print(f"[warn] contact book unavailable: {ex}", file=sys.stderr)
    return known


LI_PLACES = ["United Arab Emirates", "Singapore", "United Kingdom", "United States", "Australia", "Germany", "Netherlands", "Switzerland", "Canada",
             "Saudi Arabia", "Ireland", "France", "Sweden", "Denmark", "Luxembourg", "New Zealand", "Qatar", "Hong Kong", "Remote"]


def linkedin_world():
    """Free LinkedIn Jobs outside India through python-jobspy (public guest pages, no login): international titles x priority countries, run in
    parallel threads. A search that returns nothing (rate-limited) is skipped; nothing here uses Apify."""
    from concurrent.futures import ThreadPoolExecutor
    titles = lines("international_titles.txt")
    per = int(os.getenv("LI_WORLD_PER_COUNTRY", "8"))
    import random
    tasks = []
    for place in LI_PLACES:
        for t in random.sample(titles, min(per, len(titles))):
            tasks.append((t, place))

    def one(a):
        t, place = a
        try:
            from jobspy import scrape_jobs
            import time
            time.sleep(random.uniform(0.5, 3))
            df = scrape_jobs(site_name=["linkedin"], search_term=t, location=("" if place == "Remote" else place), is_remote=(place == "Remote"),
                             results_wanted=int(os.getenv("LI_WORLD_RESULTS", "20")), hours_old=72, verbose=0, linkedin_fetch_description=False)
        except Exception as e:
            print(f"[warn] linkedin_world {t!r} {place}: {str(e)[:80]}", file=sys.stderr)
            return []
        out = []
        for r in df.where(df.notna(), None).to_dict("records"):
            out.append(job("LinkedIn Jobs", r.get("title"), r.get("company"), r.get("location") or place, str(r.get("date_posted") or ""),
                           r.get("job_url"), r.get("job_url_direct"), r.get("description"), r.get("job_level") or "", r.get("company_url"), r.get("company_url_direct")))
        return out

    res = []
    with ThreadPoolExecutor(max_workers=int(os.getenv("LI_WORLD_THREADS", "4"))) as ex:
        for r in ex.map(one, tasks):
            res += r
    print(f"linkedin_world: {len(tasks)} searches, {len(res)} jobs")
    return res


def browser_job_posts():
    """Public LinkedIn hiring posts via a real headless browser on Yahoo/Brave: no API and no key (ENABLE_BROWSER_SEARCH=false turns it off)."""
    if os.getenv("ENABLE_BROWSER_SEARCH", "true").lower() != "true":
        return []
    import random, browser_search
    qs = [q for q in lines("job_google_queries.txt") if "linkedin.com/posts" in q]; random.shuffle(qs)
    qs = qs[:int(os.getenv("JOB_BROWSER_QUERIES", "14"))]
    out = []
    for it in browser_search.search(qs):
        txt = (it["title"] + ". " + it["text"]).strip()
        if re.search(r"open to work|looking for (a )?(job|role|opportunit)|seeking (a )?(job|employment)", txt, re.I): continue
        out.append(job("LinkedIn post", it["title"][:120] or "LinkedIn hiring post", "", "", "", it["link"], "", txt, "", "", ""))
    print(f"browser_job_posts: {len(qs)} queries, {len(out)} posts")
    return out


def google_job_posts():
    """Public LinkedIn hiring posts found through Google Programmable Search (free 100 queries/day; needs GOOGLE_CSE_KEY + GOOGLE_CSE_ID)."""
    key, cx = os.getenv("GOOGLE_CSE_KEY"), os.getenv("GOOGLE_CSE_ID")
    if not key or not cx:
        return browser_job_posts()                                           # no key: the same posts through a keyless headless-browser search
    import random
    qs = lines("job_google_queries.txt"); random.shuffle(qs); qs = qs[:int(os.getenv("JOB_GOOGLE_QUERIES", "40"))]
    out = []
    for q in qs:
        for start in (1, 11):
            try:
                r = requests.get("https://www.googleapis.com/customsearch/v1", params={"key": key, "cx": cx, "q": q, "num": 10, "start": start, "dateRestrict": "w2"}, timeout=30)
                if r.status_code != 200:
                    print(f"[warn] google job posts {r.status_code}: {r.text[:100]}", file=sys.stderr); break
                items = r.json().get("items") or []
                for it in items:
                    link = it.get("link", "")
                    if "linkedin.com/" not in link: continue
                    txt = it.get("title", "") + ". " + it.get("snippet", "")
                    if re.search(r"open to work|looking for (a )?(job|role|opportunit)|seeking (a )?(job|employment)", txt, re.I): continue
                    out.append(job("LinkedIn post", it.get("title", "")[:120], "", "", "", link, "", txt, "", "", ""))
                if len(items) < 10: break
            except Exception as e:
                print(f"[warn] google job posts: {str(e)[:80]}", file=sys.stderr); break
    print(f"google_job_posts: {len(out)} posts")
    return out


# ---- Entry point + filter ------------------------------------------------------------------------------------
def collect_jobs(spreadsheet=None):
    """JOB_BACKEND=jobspy (default, free): scrape with python-jobspy; a board that keeps returning nothing
    (blocked / rate-limited) is switched to its paid Apify actor for the rest of the run (APIFY_FALLBACK).
    JOB_BACKEND=apify: Apify only. JOB_BACKEND=both: jobspy plus Apify."""
    import random, time
    titles = lines("job_titles.txt")
    backend = os.getenv("JOB_BACKEND", "jobspy").lower()
    fallback = os.getenv("APIFY_FALLBACK", "false").lower() == "true"
    jobs, blocked, fails = [], set(), {}
    if os.getenv("JOBS_FREE_ONLY", "no") == "yes":                       # between nightly runs: only Google Jobs and the free / open source feeds (fast, no board scraping)
        import more_sources
        jobs = more_sources.collect()
        for fn in (remotive, remoteok, hn_hiring):
            try: jobs += fn()
            except Exception as e: print(f"[warn] {fn.__name__} failed: {e}", file=sys.stderr)
        print(f"Free sources: {len(jobs)} postings fetched (Google Jobs and open feeds)")
        return jobs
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
        try:
            jobs += google_job_posts()
        except Exception as e:
            print(f"[warn] google_job_posts failed: {e}", file=sys.stderr)
        if os.getenv("ENABLE_LINKEDIN_WORLD", "true").lower() == "true":
            try:
                jobs += linkedin_world()
            except Exception as e:
                print(f"[warn] linkedin_world failed: {e}", file=sys.stderr)
        try:
            jobs += bayt_free(titles)                                            # free replacement for the paid Bayt actor
        except Exception as e:
            print(f"[warn] bayt_free failed: {e}", file=sys.stderr)
        if os.getenv("ENABLE_PAID_BOARDS", "false").lower() == "true":    # Apify-only boards: off by default, free sources first
            jobs += iimjobs(titles)
            jobs += instahyre(titles)
            jobs += shine(titles)
            jobs += gulftalent(titles)
    if os.getenv("ENABLE_OFFICIAL_APIS", "true").lower() == "true":
        jobs += remotive() + remoteok() + hn_hiring()
        if os.getenv("ENABLE_INTERNATIONAL", "true").lower() == "true":
            import portals
            jobs += portals.collect()
        if os.getenv("ENABLE_ATS", "true").lower() == "true":     # official public feeds of company ATS boards
            try:
                import ats
                jobs += ats.collect()
            except Exception as e:
                print(f"[warn] ats failed: {e}", file=sys.stderr)
        for t in titles:
            jobs += adzuna(t) + jooble(t)
    if os.getenv("ENABLE_MORE_SOURCES", "true").lower() == "true":    # free extras: Google Jobs, public feeds, India boards
        try:
            import more_sources
            jobs += more_sources.collect()
        except Exception as e:
            print(f"[warn] more_sources failed: {e}", file=sys.stderr)
    if os.getenv("ENABLE_RSS_FEEDS", "true").lower() == "true":       # Google Alerts RSS + public feeds -> rule-based detection (rssjobs package)
        try:
            import rssjobs
            jobs += rssjobs.collect(spreadsheet)
        except Exception as e:
            print(f"[warn] rssjobs failed: {e}", file=sys.stderr)
    if os.getenv("ENABLE_JOB_ALERTS", "true").lower() == "true":      # job-alert emails from LinkedIn, Naukri, Indeed and the rest
        try:
            import job_alerts
            jobs += job_alerts.collect()
        except Exception as e:
            print(f"[warn] job alerts failed: {e}", file=sys.stderr)
    if os.getenv("ENABLE_CAREER_PAGES", "true").lower() == "true":
        jobs += company_jobs()
        names = lines("seed_companies.txt") + [j["company"] for j in jobs if j["company"]]
        try:                                              # companies found through funding news and newsletters are searched too
            import intel
            names += intel.company_names(spreadsheet)
            jobs += intel.careers_jobs(spreadsheet)
        except Exception as e:
            print(f"[warn] intel companies: {e}", file=sys.stderr)
        jobs += discovered_board_jobs(spreadsheet, names)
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
    if blocked_company(j["company"], title, j["url"], j["apply_url"], j["company_url"], j["desc"][:300]):
        return False
    if NONROLE_RE.search(title) and not STRICT_PM_RE.search(title):
        return False
    if os.getenv("TARGET_LEVEL_ONLY", "true") == "true" and wrong_level(title):
        return False                                   # only Product Manager / Senior Product Manager level roles
    if os.getenv("MAX_MIN_YEARS", "7") != "0" and too_senior(f"{title}. {j['desc'][:6000]}", int(os.getenv("MAX_MIN_YEARS", "7"))):
        return False                                   # asks for 5+ years as the minimum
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
    import portals
    for fn, args in ((portals.mycareersfuture, (["product manager"],)), (portals.arbeitsagentur, (["product manager"],)),
                     (portals.eures, (["product manager"],)), (portals.weworkremotely, ()), (portals.workinluxembourg, (3,)), (portals.ycombinator, ())):
        got = fn(*args)
        print(f"portal {fn.__name__}: {len(got)} jobs" + (f" e.g. {got[0]['title']} @ {got[0]['company']}" if got else ""))
    for name in ("Delhivery", "Arctic Wolf", "Meesho", "Kiwi Insurance", "GoKwik", "Nykaa", "Heizen", "Comet"):
        dom = guess_domain(name)
        print(f"contact lookup {name}: domain={dom or '-'} emails={site_emails(dom) if dom else []}")
    for name, fn in (("remotive", remotive), ("remoteok", remoteok), ("hn_hiring", hn_hiring)):
        r = fn()
        print(f"{name}: {len(r)} jobs, {sum(1 for j in r if keep_job(j))} matching")
    seed = lines("seed_companies.txt")
    with ThreadPoolExecutor(8) as ex:
        found = list(ex.map(find_board, seed))
    print(f"boards found for {sum(1 for _, a, _ in found if a)} of {len(seed)} seed companies:")
    print("  " + ", ".join(f"{n}={a}:{t}" for n, a, t in found if a))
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
