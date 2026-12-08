"""International job portals. Official/public APIs only, no Apify, no paid keys required.
  MyCareersFuture (Singapore government), Bundesagentur fur Arbeit (Germany), EURES (EU), WeWorkRemotely (RSS),
  Adzuna and Jooble across the countries in countries.txt (those two need free keys, skipped if absent).
Every function returns [] on any failure so one blocked portal never stops a run."""
import os, re, sys
from datetime import datetime, timezone
import requests
import sources as S

UA = {"User-Agent": "Mozilla/5.0 (compatible; job-research/1.0)"}
PER = int(os.getenv("INTL_PER_SEARCH", "20"))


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


def collect():
    ts, cs, jobs = titles(), countries(), []
    for fn, args in ((mycareersfuture, (ts[:3],)), (arbeitsagentur, (ts[:3],)), (eures, (ts,)), (weworkremotely, ())):
        try:
            got = fn(*args)
        except Exception as e:
            print(f"[warn] {fn.__name__} failed: {e}", file=sys.stderr)
            got = []
        print(f"portal {fn.__name__}: {len(got)} jobs")
        jobs += got
    n = 0
    for c in cs:
        try:
            got = adzuna_country(c["adzuna"], c["name"], ts) + jooble_country(c["name"], ts)
        except Exception as e:
            print(f"[warn] {c['name']} failed: {e}", file=sys.stderr)
            got = []
        n += len(got)
        jobs += got
    print(f"portal adzuna/jooble across {len(cs)} countries: {n} jobs")
    return jobs
