"""Free, official public job feeds of company applicant-tracking systems (Greenhouse, Lever, Ashby).
No key, no scraping of HTML, no LinkedIn: the employer publishes these on purpose. Slugs live in ats_companies.txt;
a slug that does not exist on a given ATS just returns 404 and is skipped."""
import sys, re
from concurrent.futures import ThreadPoolExecutor
import requests
import sources as S

UA = {"User-Agent": "Mozilla/5.0 (compatible; job-search-script)"}


def slugs():
    try:
        return sorted({l.split("#")[0].strip().lower() for l in open("ats_companies.txt") if l.split("#")[0].strip()})
    except OSError:
        return []


def _get(url):
    try:
        r = requests.get(url, headers=UA, timeout=15)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def one(slug):
    import roles
    out = []
    d = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    for j in (d or {}).get("jobs", []):
        if roles.ROLE_RE.search(j.get("title") or ""):
            out.append(S.job("Greenhouse", j["title"], slug.title(), S.g(j, "location", "name"), "", j.get("absolute_url"), j.get("absolute_url"), ""))
    d = _get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    for j in (d if isinstance(d, list) else []):
        if roles.ROLE_RE.search(j.get("text") or ""):
            out.append(S.job("Lever", j["text"], slug.title(), S.g(j, "categories", "location"), S.strip_html(j.get("descriptionPlain") or "")[:2000],
                             j.get("hostedUrl"), j.get("hostedUrl"), ""))
    d = _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    for j in (d or {}).get("jobs", []):
        if roles.ROLE_RE.search(j.get("title") or ""):
            out.append(S.job("Ashby", j["title"], slug.title(), j.get("location") or "", S.strip_html(j.get("descriptionPlain") or j.get("descriptionHtml") or "")[:2000],
                             j.get("jobUrl"), j.get("jobUrl"), ""))
    # SmartRecruiters: official public postings API (paged, 100 at a time)
    d = _get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100")
    for j in (d or {}).get("content", []):
        if roles.ROLE_RE.search(j.get("name") or ""):
            loc = j.get("location") or {}
            url = f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}"
            out.append(S.job("SmartRecruiters", j["name"], (j.get("company") or {}).get("name") or slug.title(),
                             ", ".join(x for x in (loc.get("city"), loc.get("country", "").upper()) if x), "", url, url, ""))
    return out


def collect():
    sl = slugs()
    with ThreadPoolExecutor(12) as ex:
        res = list(ex.map(one, sl))
    jobs = [j for r in res for j in r]
    print(f"portal ats (greenhouse/lever/ashby): {len(jobs)} jobs from {sum(1 for r in res if r)} of {len(sl)} companies")
    return jobs
