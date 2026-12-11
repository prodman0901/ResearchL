"""International job portals. Official/public APIs only, no Apify, no paid keys required.
  MyCareersFuture (Singapore government), Bundesagentur fur Arbeit (Germany), EURES (EU), WeWorkRemotely (RSS),
  Adzuna and Jooble across the countries in countries.txt (those two need free keys, skipped if absent).
Every function returns [] on any failure so one blocked portal never stops a run."""
import os, re, sys, time
from datetime import datetime, timezone
import requests
import sources as S

UA = {"User-Agent": "Mozilla/5.0 (compatible; job-research/1.0)"}
PER = int(os.getenv("INTL_PER_SEARCH", "20"))
MAX_SECONDS = int(os.getenv("INTL_MAX_SECONDS", "900"))   # time budget for the per-country Indeed searches


def titles():
    try:
        return [l.strip() for l in open("international_titles.txt") if l.strip() and not l.startswith("#")]
    except OSError:
        return ["product manager"]


def countries():
    out = []
    try:
        for l in open("countries.txt"):
            if l.strip() and not l.startswith("#"):
                p = [x.strip() for x in l.split("|")] + ["", "", ""]
                out.append({"tier": int(p[0] or 3), "name": p[1], "adzuna": p[2]})
    except OSError:
        pass
    day = datetime.now(timezone.utc).toordinal()
    return [c for c in out if c["tier"] < 3 or day % 2 == 0]       # tier 3 every other day


def _get(url, **kw):
    try:
        r = requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=25, **kw)
        if r.status_code != 200:
            print(f"[info] {url.split('?')[0]} -> HTTP {r.status_code} {r.text[:120]!r}", file=sys.stderr)
        return r if r.status_code == 200 else None
    except Exception as e:
        print(f"[info] {url.split('?')[0]} failed: {e}", file=sys.stderr)
        return None


def mycareersfuture(ts):
    """Singapore government portal (public JSON API)."""
    out = []
    for t in ts:
        r = _get("https://api.mycareersfuture.gov.sg/v2/jobs", params={"search": t, "limit": PER, "page": 0, "sortBy": "new_posting_date"})
        for j in (r.json().get("results", []) if r else []):
            url = (j.get("metadata") or {}).get("jobDetailsUrl") or f"https://www.mycareersfuture.gov.sg/job/{j.get('uuid', '')}"
            out.append(S.job("MyCareersFuture", j.get("title"), S.g(j, "postedCompany", "name"), "Singapore",
                             S.g(j, "metadata", "newPostingDate"), url, url, S.strip_html(j.get("description"))))
    return out


def arbeitsagentur(ts):
    """German Federal Employment Agency open job API. English titles work; many postings are in German."""
    out = []
    for t in ts:
        r = None
        for base in ("https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v4/jobs",
                     "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v4/app/jobs"):
            r = _get(base, params={"was": t, "size": PER, "page": 1}, headers={"X-API-Key": "jobboerse-jobsuche"})
            if r:
                break
        for j in (r.json().get("stellenangebote", []) if r else []):
            ref = j.get("refnr", "")
            url = j.get("externeUrl") or f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}"
            loc = S.g(j, "arbeitsort", "ort")
            out.append(S.job("Arbeitsagentur", j.get("titel"), j.get("arbeitgeber"), f"{loc}, Germany".strip(", "),
                             j.get("aktuelleVeroeffentlichungsdatum"), f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}", url, ""))
    return out


def eures(ts):
    """EU job mobility portal. Unofficial search endpoint of the public website; best effort."""
    out = []
    for t in ts[:4]:
        body = {"resultsPerPage": PER, "page": 1, "sortSearch": "MOST_RECENT",
                "keywords": [{"keyword": t, "specificSearchCode": "EVERYWHERE"}], "publicationPeriod": "LAST_WEEK",
                "occupationUris": [], "skillUris": [], "requiredExperienceCodes": [], "positionScheduleCodes": [],
                "sectorCodes": [], "educationAndQualificationLevelCodes": [], "positionOfferingCodes": [],
                "locationCodes": [], "euresFlagCodes": [], "otherBenefitsCodes": [], "requiredLanguages": [],
                "minNumberPost": None, "sessionId": "job-research"}
        try:
            r = requests.post("https://europa.eu/eures/api/jv-searchengine/public/jv-search/search", json=body,
                              headers=UA, timeout=30)
            d = r.json() if r.status_code == 200 else {}
        except Exception:
            d = {}
        for j in d.get("jvs", []):
            loc = ", ".join(f"{k}" for k in (j.get("locationMap") or {}).keys())
            url = f"https://europa.eu/eures/portal/jv-se/jv-details/{j.get('id', '')}"
            out.append(S.job("EURES", j.get("title"), S.g(j, "employer", "name"), loc, j.get("creationDate"), url, url,
                             S.strip_html(j.get("description"))))
    return out


def weworkremotely():
    out = []
    r = _get("https://weworkremotely.com/categories/remote-product-jobs.rss")
    if not r:
        return out
    for it in re.findall(r"<item>(.*?)</item>", r.text, re.S):
        def tag(n):
            m = re.search(rf"<{n}[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{n}>", it, re.S)
            return m.group(1).strip() if m else ""
        title = tag("title")
        company, _, role = title.partition(": ")
        out.append(S.job("WeWorkRemotely", role or title, company if role else "", tag("region") or "Remote", tag("pubDate"),
                         tag("link"), tag("link"), S.strip_html(tag("description"))))
    return out


def adzuna_country(code, name, ts):
    i, k = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not (i and k and code):
        return []
    out = []
    for t in ts[:4]:
        r = _get(f"https://api.adzuna.com/v1/api/jobs/{code}/search/1",
                 params={"app_id": i, "app_key": k, "what": t, "results_per_page": PER, "max_days_old": 3,
                         "content-type": "application/json"})
        for j in (r.json().get("results", []) if r else []):
            out.append(S.job(f"Adzuna {code.upper()}", j.get("title"), S.g(j, "company", "display_name"),
                             f"{S.g(j, 'location', 'display_name')}, {name}", j.get("created"), j.get("redirect_url"),
                             j.get("redirect_url"), j.get("description")))
    return out


def jooble_country(name, ts):
    key = os.getenv("JOOBLE_KEY")
    if not key:
        return []
    out = []
    for t in ts[:3]:
        try:
            d = requests.post(f"https://jooble.org/api/{key}", json={"keywords": t, "location": name, "page": 1},
                              timeout=25).json()
        except Exception:
            continue
        for j in d.get("jobs", [])[:PER]:
            out.append(S.job(f"Jooble {name}", j.get("title"), j.get("company"), j.get("location") or name, j.get("updated"),
                             j.get("link"), j.get("link"), S.strip_html(j.get("snippet"))))
    return out


LU_TAIL = re.compile(r"\s*(Permanent contract|Fixed-term contract|Self-employed/Freelance|Temporary|Internship|Apprenticeship)\b.*$", re.I | re.S)


def workinluxembourg(max_pages=61):
    """Work in Luxembourg job board (jobs.workinluxembourg.com): plain HTML list, 10 offers a page. Reads every page,
    keeps product/strategy roles, then opens each kept offer for its description."""
    import roles
    out, seen = [], set()
    for p in range(max_pages):
        r = _get("https://jobs.workinluxembourg.com/offers", params={"page": p})
        if not r:
            break
        found = re.findall(r'<a[^>]+href="(/offers/[0-9a-f-]{36})"[^>]*>(.*?)</a>', r.text, re.S)
        if not found:
            break
        for href, inner in found:
            url = "https://jobs.workinluxembourg.com" + href
            text = S.strip_html(inner)
            title = LU_TAIL.sub("", text).strip()
            if url in seen or not roles.ROLE_RE.search(title):
                continue
            seen.add(url)
            d = _get(url)
            out.append(S.job("Work in Luxembourg", title, "", "Luxembourg", "", url, url, S.strip_html(d.text)[:3500] if d else ""))
        time.sleep(0.3)
    return out


YC_PAGES = ["https://www.ycombinator.com/jobs/role/product-manager",
            "https://www.ycombinator.com/jobs/role/product-manager/remote",
            "https://www.ycombinator.com/jobs/location/india"]


def ycombinator():
    """Y Combinator startup jobs (server-rendered pages). Anchors look like /companies/<slug>/jobs/<id>-<title>."""
    import roles
    out, seen = [], set()
    for page_url in YC_PAGES:
        r = _get(page_url)
        if not r:
            continue
        for href, inner in re.findall(r'<a[^>]+href="((?:https://www\.ycombinator\.com)?/companies/[a-z0-9-]+/jobs/[A-Za-z0-9]+-[^"?#]+)"[^>]*>(.*?)</a>', r.text, re.S):
            url = href if href.startswith("http") else "https://www.ycombinator.com" + href
            import html as _h; title = _h.unescape(S.strip_html(inner)).strip()
            slug = re.search(r"/companies/([a-z0-9-]+)/", url).group(1)
            if url in seen or not title or not roles.ROLE_RE.search(title):
                continue
            seen.add(url)
            out.append(S.job("YC Jobs", title, slug.replace("-", " ").title(), "Remote / see listing", "", url, url, ""))
    return out


# ---- National "Work in ..." job boards (found by inspecting each site; plain requests, no browser) ------------------------
def _keep_title(t):
    import roles
    return bool(t) and bool(roles.ROLE_RE.search(t))


def arbeidsplassen(ts):
    """Norway (NAV). Server-rendered list: /stillinger/stilling/<id>."""
    import html as h
    out, seen = [], set()
    for t in ts[:3]:
        r = _get("https://arbeidsplassen.nav.no/stillinger", params={"q": t})
        for href, inner in (re.findall(r'<a[^>]+href="(/stillinger/stilling/[0-9a-f-]{36})"[^>]*>(.*?)</a>', r.text, re.S) if r else []):
            title = h.unescape(S.strip_html(inner)).strip()
            url = "https://arbeidsplassen.nav.no" + href
            if url in seen or not _keep_title(title):
                continue
            seen.add(url)
            out.append(S.job("Arbeidsplassen NO", title, "", "Norway", "", url, url, ""))
    return out


def bigco_sites(ts):
    """Wells Fargo and Apple career sites (server-rendered lists, India filter), several result pages each."""
    import html as h
    out, seen = [], set()
    specs = [("Wells Fargo", "https://www.wellsfargojobs.com", "https://www.wellsfargojobs.com/en/jobs/",
              lambda t, pg: {"search": t, "country": "India", "pagesize": 20, "page": pg}, r'href="(/en/jobs/r-\d+/[^"]+)"[^>]*>(.*?)</a>'),
             ("Apple", "https://jobs.apple.com", "https://jobs.apple.com/en-in/search",
              lambda t, pg: {"location": "india-INDC", "search": t, "page": pg}, r'href="(/en-in/details/\d+/[^"?]+)[^"]*"[^>]*>(.*?)</a>')]
    for name, base, url0, params, rx in specs:
        for t in ("product manager", "product owner", "technical program manager")[:3]:
            for pg in (1, 2, 3):
                r = _get(url0, params=params(t, pg))
                items = re.findall(rx, r.text, re.S) if r else []
                if not items:
                    break
                for href, inner in items:
                    title = h.unescape(S.strip_html(inner)).strip()
                    url = base + href
                    if url in seen or not title or not _keep_title(title):
                        continue
                    seen.add(url)
                    out.append(S.job(name, title, name, "India", "", url, url, ""))
    return out


def turbohire_browser():
    """TurboHire career pages (Navi, ...): open the page and read the job list the page itself loads. turbohire_orgs.txt = page URLs."""
    import json as _j
    out = []
    try:
        urls = [l.strip() for l in open("turbohire_orgs.txt") if l.strip().startswith("http")]
    except OSError:
        return out
    sp = _browser()
    if not sp or not urls:
        return out
    try:
        with sp() as pw:
            b = pw.chromium.launch()
            for u in urls:
                got = []
                pg = b.new_page()
                def on(r, got=got):
                    if "filteredjobs" in r.url:
                        try:
                            got.append(r.json())
                        except Exception:
                            pass
                pg.on("response", on)
                try:
                    pg.goto(u, timeout=60000); pg.wait_for_timeout(9000)
                except Exception:
                    pass
                comp = (pg.title() or "").strip() or u.split("//")[1].split(".")[0].title()
                for d in got:
                    for j in d.get("Result") or []:
                        t = j.get("JobTitle") or ""
                        if not _keep_title(t):
                            continue
                        loc = ""
                        try:
                            loc = ", ".join(x.get("Address", "") for x in _j.loads(j.get("Location") or "[]"))
                        except Exception:
                            pass
                        out.append(S.job("TurboHire", t, comp, loc, j.get("PublishedDate") or "", u, u, ""))
                pg.close()
    except Exception as e:
        print(f"[warn] turbohire: {e}", file=sys.stderr)
    return out


def free_job_apis(ts):
    """Free public job APIs/feeds: Arbeitnow (Germany/DACH), Sweden's official JobTech API, and remote boards
    (Remotive, RemoteOK, Himalayas, Jobicy, Working Nomads, We Work Remotely). Titles are filtered by role."""
    import html as h
    out = []

    def add(src, title, comp, loc, url, desc="", posted=""):
        title = h.unescape(S.strip_html(title or "")).strip()
        if title and url and _keep_title(title):
            out.append(S.job(src, title, comp or "", loc or "", posted, url, url, S.strip_html(desc or "")[:1500]))

    def jget(url, **kw):
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; job-search-script)", "Accept": "application/json"}, timeout=25, **kw)
            return r.json() if r.status_code == 200 else None
        except Exception:
            return None
    for pg in range(1, 6):
        d = jget("https://www.arbeitnow.com/api/job-board-api", params={"page": pg}) or {}
        for j in d.get("data", []):
            add("Arbeitnow DE", j.get("title"), j.get("company_name"), j.get("location"), j.get("url"), j.get("description"))
    for q in ("product manager", "product owner", "produktmanager"):
        d = jget("https://jobsearch.api.jobtechdev.se/search", params={"q": q, "limit": 100}) or {}
        for j in d.get("hits", []):
            add("JobTech SE", j.get("headline"), (j.get("employer") or {}).get("name"), (j.get("workplace_address") or {}).get("municipality") or "Sweden",
                j.get("webpage_url"), (j.get("description") or {}).get("text"), j.get("publication_date"))
    d = jget("https://remotive.com/api/remote-jobs", params={"search": "product"}) or {}
    for j in d.get("jobs", []):
        add("Remotive", j.get("title"), j.get("company_name"), j.get("candidate_required_location") or "Remote", j.get("url"), j.get("description"), j.get("publication_date"))
    d = jget("https://remoteok.com/api") or []
    for j in d if isinstance(d, list) else []:
        if isinstance(j, dict) and j.get("position"):
            add("RemoteOK", j.get("position"), j.get("company"), j.get("location") or "Remote", j.get("url"), j.get("description"), j.get("date"))
    d = jget("https://himalayas.app/jobs/api", params={"limit": 100, "q": "product"}) or {}
    for j in d.get("jobs", []):
        add("Himalayas", j.get("title"), j.get("companyName"), ", ".join(j.get("locationRestrictions") or []) or "Remote", j.get("applicationLink") or j.get("guid"), j.get("description"), j.get("pubDate"))
    d = jget("https://jobicy.com/api/v2/remote-jobs", params={"count": 50, "tag": "product manager"}) or {}
    for j in d.get("jobs", []):
        add("Jobicy", j.get("jobTitle"), j.get("companyName"), j.get("jobGeo") or "Remote", j.get("url"), j.get("jobDescription"), j.get("pubDate"))
    d = jget("https://www.workingnomads.com/api/exposed_jobs/") or []
    for j in d if isinstance(d, list) else []:
        add("Working Nomads", j.get("title"), j.get("company_name"), j.get("location") or "Remote", j.get("url"), j.get("description"), j.get("pub_date"))
    try:
        r = requests.get("https://weworkremotely.com/categories/remote-product-jobs.rss", headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
        for it in re.findall(r"<item>(.*?)</item>", r.text, re.S):
            t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", it, re.S)
            l = re.search(r"<link>(.*?)</link>", it, re.S)
            if t and l:
                comp, _, role = t.group(1).partition(":")
                add("We Work Remotely", role or comp, comp if role else "", "Remote", l.group(1).strip())
    except Exception:
        pass
    return list({j["url"]: j for j in out}.values())


def workinsweden(ts):
    """Sweden. Server-rendered search: /jobs/?s=<term>, job pages /jobs/<slug>-<id>/."""
    import html as h
    out, seen = [], set()
    for t in ts[:4]:
        r = _get("https://jobs.workinsweden.com/jobs/", params={"s": t})
        for href, inner in (re.findall(r'<a[^>]+href="(https://jobs\.workinsweden\.com/jobs/[a-z0-9-]+-\d+/)"[^>]*>(.*?)</a>', r.text, re.S) if r else []):
            title = h.unescape(S.strip_html(inner)).strip()
            if href in seen or not _keep_title(title):
                continue
            seen.add(href)
            out.append(S.job("Work in Sweden", title, "", "Sweden", "", href, href, ""))
    return out


def workinestonia(ts):
    """Estonia. workinestonia.com/job/ lists vacancies from cv.ee; company and title are in the cv.ee link."""
    out, seen = [], set()
    for t in ts[:4]:
        r = _get("https://workinestonia.com/job/", params={"job-s": t})
        for m in (re.finditer(r'https://cv\.ee/vacancy/(\d+)/([a-z0-9-]+)/([a-z0-9-]+)', r.text) if r else []):
            url = m.group(0)
            title = m.group(3).replace("-", " ").title()
            if url in seen or not _keep_title(title):
                continue
            seen.add(url)
            out.append(S.job("Work in Estonia", title, m.group(2).replace("-", " ").title(), "Estonia", "", url, url, ""))
    return out


def workinlithuania(max_pages=15):
    """Lithuania. JSON feed behind jobs.workinlithuania.com (CVbankas); no server-side search, so read recent pages and filter."""
    out = []
    for p in range(1, max_pages + 1):
        r = _get("https://jobs.workinlithuania.com/api/job-offers", params={"sort": "-created_at", "page": p})
        d = r.json() if r else {}
        for j in d.get("data", []):
            name = j.get("name") or ""
            title = name.split("|")[0].strip()
            if _keep_title(title):
                out.append(S.job("Work in Lithuania", title, S.g(j, "company", "name"), (j.get("location") or "") + ", Lithuania",
                                 "", j.get("slug"), j.get("slug"), ""))
        if p >= (d.get("meta") or {}).get("last_page", p):
            break
    return out


def jobsireland(max_pages=8):
    """Ireland (JobsIreland). JSON feed /api/jobs; reads the most recent pages and filters by title."""
    out = []
    for p in range(max_pages):
        r = _get("https://jobsireland.ie/api/jobs", params={"limit": 100, "offset": p * 100})
        d = r.json() if r else {}
        rows = d.get("data", [])
        for j in rows:
            title = j.get("positionTitle") or ""
            if _keep_title(title):
                url = f"https://jobsireland.ie/search-jobs/description?id={j.get('id', '')}"
                loc = ", ".join(x for x in (S.g(j, "location", "CITY"), S.g(j, "location", "COUNTY"), "Ireland") if x)
                out.append(S.job("JobsIreland", title, j.get("companyName"), loc, "", url, url, ""))
        if not rows or (p + 1) * 100 >= d.get("totalCount", 0):
            break
    return out


def workinfinland(max_pages=20):
    """Finland (Work in Finland). JSON feed /api/jobs/; reads recent pages and filters by title."""
    out = []
    for p in range(1, max_pages + 1):
        r = _get("https://www.workinfinland.com/api/jobs/", params={"limit": 50, "page": p})
        d = r.json() if r else {}
        for j in d.get("jobs", []):
            title = j.get("title") or ""
            emp = j.get("employer")
            company = emp.get("name") if isinstance(emp, dict) else (emp or "")
            if _keep_title(title):
                out.append(S.job("Work in Finland", title, company, "Finland", "", j.get("externalUrl"), j.get("externalUrl"), ""))
        if p >= d.get("totalPages", p):
            break
    return out


def _browser():
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except Exception:
        return None


def workinluxembourg_browser(max_pages=61):
    """Luxembourg: the site's own XHR needs headers a plain request lacks, so load each list page in a headless browser
    and read the JSON it fetches. Titles are filtered by role."""
    sp = _browser()
    if not sp:
        return []
    out = []
    with sp() as pw:
        b = pw.chromium.launch()
        for p in range(max_pages):
            pg = b.new_page(); got = []
            pg.on("response", lambda r, got=got: got.append(r) if "/api/job-boards/offers" in r.url and r.status == 200 else None)
            try:
                pg.goto(f"https://jobs.workinluxembourg.com/offers?page={p}", wait_until="networkidle", timeout=40000)
                pg.wait_for_timeout(1500)
                d = got[0].json() if got else {}
            except Exception:
                d = {}
            pg.close()
            for j in d.get("content", []):
                t = j.get("titles") or {}
                title = t.get("en") or t.get("fr") or t.get("de") or ""
                if _keep_title(title):
                    url = f"https://jobs.workinluxembourg.com/offers/{j.get('id')}"
                    out.append(S.job("Work in Luxembourg", title, j.get("exhibitorName"), "Luxembourg", "", url, url, ""))
            if not d or p + 1 >= d.get("totalPages", p + 1):
                break
        b.close()
    return out


def workindenmark_browser(ts):
    """Denmark (Jobnet): the search endpoint needs the browser's x-csrf header, so call it from inside the loaded page."""
    import urllib.parse as up
    sp = _browser()
    if not sp:
        return []
    js = """async (u) => { const r = await fetch(u, {headers: {'x-csrf': '1', 'content-type': 'application/json'}});
                           return r.ok ? await r.json() : {status: r.status}; }"""
    out, seen = [], set()
    with sp() as pw:
        b = pw.chromium.launch()
        pg = b.new_page()
        try:
            pg.goto("https://workindenmark.jobnet.dk/find-job", wait_until="networkidle", timeout=40000)
        except Exception:
            pass
        for t in ts[:5]:
            for page in (1, 2, 3):
                try:
                    d = pg.evaluate(js, "/bff/FindJob/Search?resultsPerPage=50&pageNumber=%d&orderType=BestMatch&kmRadius=50&searchString=%s" % (page, up.quote(t)))
                except Exception:
                    d = {}
                ads = d.get("jobAds") or []
                for j in ads:
                    title = j.get("title") or j.get("occupation") or ""
                    url = j.get("jobAdUrl") or ""
                    if not url or url in seen or not _keep_title(title):
                        continue
                    seen.add(url)
                    out.append(S.job("Work in Denmark", title, j.get("hiringOrgName"), (j.get("municipality") or "") + ", Denmark",
                                     S.strip_html(j.get("description") or "")[:2000], url, url, ""))
                if len(ads) < 50:
                    break
        b.close()
    return out


def workinaustria(ts):
    """Austria. The site's Solr JSON endpoint works with plain requests."""
    out, seen = [], set()
    for t in ts[:4]:
        r = _get("https://api.workinaustria.com/en/employees/jobs", params={
            "tx_solr[action]": "results", "tx_solr[controller]": "Search", "tx_solr[cuid]": "38222",
            "type": "7383", "tx_solr[page]": "1", "tx_solr[q]": t})
        for j in ((r.json() if r else {}).get("searchResults") or []):
            if j.get("type") != "tx_jobs_domain_model_job":
                continue
            title = j.get("title") or ""
            url = j.get("url") or j.get("link") or f"https://www.workinaustria.com/en/employees/jobs#{j.get('uid')}"
            if url in seen or not _keep_title(title):
                continue
            if url.startswith("/"):
                url = "https://www.workinaustria.com" + url
            seen.add(url)
            out.append(S.job("Work in Austria", title, j.get("company") or j.get("employer") or "", "Austria",
                             S.strip_html(j.get("content") or "")[:2000], url, url, ""))
    return out


def workinestonia_browser(ts):
    """Estonia: list is script-drawn; read the rendered cards (location / title / company, 'SEE OFFER' link)."""
    import urllib.parse as up
    sp = _browser()
    if not sp:
        return []
    js = r"""() => [...document.querySelectorAll('a')].filter(a=>/see offer/i.test(a.innerText)).map(a=>{
        let n=a, t='';
        for(let i=0;i<4&&n;i++){ n=n.parentElement; t=n?n.innerText:''; if(t.split('\n').filter(x=>x.trim()).length>=3) break; }
        return {href:a.href, text:t}; })"""
    out, seen = [], set()
    with sp() as pw:
        b = pw.chromium.launch()
        for t in ts[:1]:
            pg = b.new_page()
            try:
                pg.goto("https://workinestonia.com/job/", wait_until="networkidle", timeout=40000)
                for _ in range(25):
                    btn = pg.get_by_text(re.compile(r"^\s*load more\s*$", re.I)).first
                    if not btn.count() or not btn.is_visible():
                        break
                    btn.click(); pg.wait_for_timeout(1200)
                cards = pg.evaluate(js)
            except Exception:
                cards = []
            pg.close()
            for c in cards:
                lines = [x.strip() for x in c["text"].split("\n") if x.strip() and not re.match(r"see offer|estonia$", x.strip(), re.I)]
                if len(lines) < 2 or c["href"] in seen or not _keep_title(lines[0]):
                    continue
                seen.add(c["href"])
                out.append(S.job("Work in Estonia", lines[0], lines[1], "Estonia", "", c["href"], c["href"], ""))
        b.close()
    return out


def findajob_uk(ts):
    """UK (GOV.UK Find a job). Blocks plain requests (403) but opens in a headless browser: fill the search box, read results."""
    sp = _browser()
    if not sp:
        return []
    js = r"""() => [...document.querySelectorAll('a[href*="/jobs/"]')].filter(a=>!/read more/i.test(a.innerText)&&/\/jobs\/[0-9a-f]{20,}/.test(a.href)).map(a=>{
        let n=a.parentElement, t=''; for(let i=0;i<4&&n;i++){ t=n.innerText; if(t.split('\n').filter(x=>x.trim()).length>=3) break; n=n.parentElement; }
        return {href:a.href, title:a.innerText.trim(), text:t}; })"""
    out, seen = [], set()
    with sp() as pw:
        b = pw.chromium.launch()
        for t in ts[:4]:
            pg = b.new_page()
            try:
                import urllib.parse as up
                pg.goto("https://www.jobs.service.gov.uk/jobs/search?keywords=" + up.quote_plus(t) + "&pageNumber=1", wait_until="domcontentloaded", timeout=40000)
                pg.wait_for_timeout(1500)
                print("[uk] url", pg.url)
                for _ in range(3):
                    for c in pg.evaluate(js):
                        if c["href"] in seen or not _keep_title(c["title"]):
                            continue
                        seen.add(c["href"])
                        lines = [x.strip() for x in c["text"].split("\n") if x.strip()]
                        comp = lines[1] if len(lines) > 1 else ""
                        out.append(S.job("Find a job UK", c["title"], comp.split(" - ")[0], "United Kingdom", "", c["href"], c["href"], ""))
                    nxt = pg.get_by_role("link", name=re.compile(r"next", re.I)).first
                    if not nxt.count():
                        break
                    nxt.click(); pg.wait_for_load_state("domcontentloaded"); pg.wait_for_timeout(1000)
            except Exception as e:
                print("[uk] err", e)
            pg.close()
        b.close()
    return out


LOCAL_BOARDS = [  # (name, country, search URL with {q}, regex a job link must match)
    ("Reed", "United Kingdom", "https://www.reed.co.uk/jobs/{slug}-jobs", r"/jobs/[^/]+/\d+"),
    ("Totaljobs", "United Kingdom", "https://www.totaljobs.com/jobs/{slug}", r"/job/[^/]+/"),
    ("IrishJobs", "Ireland", "https://www.irishjobs.ie/jobs/{slug}", r"/job/[^/]+/"),
    ("StepStone", "Germany", "https://www.stepstone.de/jobs/{slug}", r"/stellenangebote--"),
    ("The Hub", "Nordics", "https://thehub.io/jobs?search={q}", r"/jobs/[0-9a-f]{20,}"),
    ("Built In", "United States", "https://builtin.com/jobs?search={q}", r"/job/"),
    ("Dice", "United States", "https://www.dice.com/jobs?q={q}", r"/job-detail/"),
    ("HelloWork", "France", "https://www.hellowork.com/fr-fr/emploi/recherche.html?k={q}", r"/fr-fr/emplois/\d+"),
    ("Pracuj.pl", "Poland", "https://www.pracuj.pl/praca/{q};kw", r"/praca/.+,oferta,\d+"),
    ("InfoJobs", "Spain", "https://www.infojobs.net/jobsearch/search-results/list.xhtml?keyword={q}", r"/of-i[0-9a-f]{10,}"),
    ("XING", "Germany", "https://www.xing.com/jobs/search?keywords={q}", r"/jobs/[a-z0-9-]+-\d+"),
    ("Job Bank", "Canada", "https://www.jobbank.gc.ca/jobsearch/jobsearch?searchstring={q}", r"/jobsearch/jobposting/\d+"),
    ("Tecnoempleo", "Spain", "https://www.tecnoempleo.com/ofertas-trabajo/?te={q}", r"/rf-[0-9a-f]+"),
    ("EnglishJobs", "Germany", "https://englishjobs.de/jobs?q={q}", r"/jobs/[^/]+"),
    ("IamExpat", "Netherlands", "https://www.iamexpat.nl/career/jobs-netherlands?search={q}", r"/career/jobs-netherlands/[^/]+/[^/]+"),
]


def local_boards(ts):
    """Local portals that open in a headless browser without a human check. Boards that show a captcha / 'verify you are human'
    page (SEEK, Pracuj, InfoJobs, JobStreet, NodeFlair, Landing.jobs, APEC ...) are not touched."""
    import urllib.parse as up
    sp = _browser()
    if not sp:
        return []
    out, seen = [], set()
    with sp() as pw:
        b = pw.chromium.launch()
        for name, country, tmpl, pat in LOCAL_BOARDS:
            for t in ts[:2]:
                pg = b.new_page()
                try:
                    pg.goto(tmpl.format(q=up.quote_plus(t), slug=re.sub(r"\W+", "-", t.lower()).strip("-")), wait_until="domcontentloaded", timeout=35000)
                    pg.wait_for_timeout(4000)
                    if re.search(r"verify|security verification|human|captcha", pg.inner_text("body")[:300], re.I):
                        pg.close(); break                       # human check: skip this board
                    items = pg.eval_on_selector_all("a[href]", "e=>e.map(a=>[a.href, a.innerText.trim()])")
                except Exception:
                    items = []
                pg.close()
                for href, text in items:
                    title = (text.split("\n")[0] if text else "").strip()
                    if not re.search(pat, href) or not title or href in seen or not _keep_title(title):
                        continue
                    seen.add(href)
                    out.append(S.job(name, title, "", country, "", href, href, ""))
        b.close()
    return out


def indeed_country(name, title):
    """Indeed in that country via the free python-jobspy library (Indeed runs a site per country)."""
    try:
        from jobspy import scrape_jobs
        df = scrape_jobs(site_name=["indeed"], search_term=title, location=name, country_indeed=name,
                         results_wanted=PER, hours_old=72, verbose=0)
    except Exception as e:
        print(f"[info] indeed {name}: {str(e)[:100]}", file=sys.stderr)
        return []
    out = []
    for r in df.where(df.notna(), None).to_dict("records"):
        out.append(S.job(f"Indeed {name}", r.get("title"), r.get("company"), r.get("location") or name,
                         str(r.get("date_posted") or ""), r.get("job_url"), r.get("job_url_direct"), r.get("description"),
                         r.get("job_level") or "", r.get("company_url"), r.get("company_url_direct")))
    return out


def career_pages_browser():
    """Company career pages that no public feed covers (Phenom, iCIMS, SuccessFactors, Avature, Darwinbox, Zoho, unidentified): open each page from
    company_pages.txt in a headless browser, 8 at a time, and take the links whose text is a wanted role (roles.py)."""
    import asyncio, roles
    from urllib.parse import urljoin
    try:
        from playwright.async_api import async_playwright
    except Exception:
        return []
    import coverage
    lines = [l.strip() for l in open("company_pages.txt") if "|" in l and l.strip().startswith(("#",)) is False]
    skip = {"workday", "greenhouse", "lever", "ashby", "smartrecruiters", "workable", "recruitee", "keka", "freshteam", "eightfold", "oracle_hcm"}
    out = []

    async def one(b, sem, line):
        name, url = line.split("|", 1)
        async with sem:
            try:
                ctx = await b.new_context(user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36")
                pg = await ctx.new_page()
                await pg.goto(url, timeout=30000, wait_until="domcontentloaded")
                await pg.wait_for_timeout(4000)
                if re.search(r"captcha|verify you are human|access denied|are you a robot", (await pg.content())[:5000], re.I):
                    await ctx.close(); return
                html = await pg.content()
                if any(h[0] in skip for h in coverage.detect(html, pg.url)):
                    await ctx.close(); return                         # a readable ATS: the feed readers already cover it
                links = await pg.eval_on_selector_all("a[href]", "els => els.map(e => [e.href, (e.innerText||e.getAttribute('aria-label')||'').trim()])")
                seen = set()
                for href, text in links:
                    t = re.sub(r"\s+", " ", text.split("\n")[0]).strip()
                    if 8 < len(t) < 120 and roles.ROLE_RE.search(t) and not roles.excluded(t) and href not in seen and href.startswith("http") \
                            and re.search(r"job|position|opening|requisition|vacanc|apply|posting|/req", href, re.I) and not re.search(r"investor|/teams?/|/category|/students|/search\?", href, re.I):
                        seen.add(href)
                        out.append(S.job("Career page", t, name, "", "", href, href, ""))
                await ctx.close()
            except Exception:
                pass

    async def run():
        async with async_playwright() as p:
            b = await p.chromium.launch()
            sem = asyncio.Semaphore(8)
            await asyncio.wait_for(asyncio.gather(*[one(b, sem, l) for l in lines], return_exceptions=True), timeout=int(os.getenv("CAREER_PAGES_BUDGET_SECS", "1500")))
            await b.close()
    try:
        asyncio.run(run())
    except Exception as e:
        print(f"[warn] career pages: {str(e)[:100]}")
    print(f"career pages: {len(out)} role links from {len(lines)} company pages")
    return out


def collect():
    ts, cs, jobs = titles(), countries(), []
    for fn, args in ((mycareersfuture, (ts[:3],)), (arbeitsagentur, (ts[:3],)), (eures, (ts,)), (weworkremotely, ()), (ycombinator, ()),
                   (arbeidsplassen, (ts,)), (workinsweden, (ts,)), (workinestonia_browser, (ts,)), (workinaustria, (ts,)), (workindenmark_browser, (ts,)), (workinluxembourg_browser, ()), (findajob_uk, (ts,)), (local_boards, (ts,)), (bigco_sites, (ts,)), (turbohire_browser, ()), (career_pages_browser, ()), (free_job_apis, (ts,)), (workinlithuania, ()),
                   (jobsireland, ()), (workinfinland, ())):
        try:
            got = fn(*args)
        except Exception as e:
            print(f"[warn] {fn.__name__} failed: {e}", file=sys.stderr)
            got = []
        print(f"portal {fn.__name__}: {len(got)} jobs")
        jobs += got
    n, t0, blocked = 0, time.time(), 0
    for c in cs:
        try:
            got = adzuna_country(c["adzuna"], c["name"], ts) + jooble_country(c["name"], ts)
            if blocked < 4 and time.time() - t0 < MAX_SECONDS:        # stop if Indeed blocks us or the time budget is used
                ind = indeed_country(c["name"], ts[0])
                blocked = 0 if ind else blocked + 1
                got += ind
        except Exception as e:
            print(f"[warn] {c['name']} failed: {e}", file=sys.stderr)
            got = []
        n += len(got)
        jobs += got
    print(f"portal adzuna/jooble across {len(cs)} countries: {n} jobs")
    return jobs
