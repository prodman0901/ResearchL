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
    d = _get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")           # Workable: public widget feed
    for j in (d or {}).get("jobs", []):
        if roles.ROLE_RE.search(j.get("title") or ""):
            url = j.get("url") or j.get("shortlink") or ""
            out.append(S.job("Workable", j["title"], (d or {}).get("name") or slug.title(),
                             ", ".join(x for x in (j.get("city"), j.get("country")) if x), S.strip_html(j.get("description") or "")[:2000], url, url, ""))
    d = _get(f"https://{slug}.recruitee.com/api/offers/")                           # Recruitee: public offers API
    for j in (d or {}).get("offers", []):
        if roles.ROLE_RE.search(j.get("title") or ""):
            url = j.get("careers_url") or ""
            out.append(S.job("Recruitee", j["title"], j.get("company_name") or slug.title(), j.get("location") or "",
                             S.strip_html(j.get("description") or "")[:2000], url, url, ""))
    out += keka(slug) + freshteam(slug)
    return out


def workday():
    """Workday career sites: the public JSON the page itself loads. Lines of workday_companies.txt: tenant|wdN|site."""
    import roles, json as _json
    out = []
    try:
        lines = [l.strip() for l in open("workday_companies.txt") if l.strip() and not l.startswith("#")]
    except OSError:
        return out
    def one_wd(line):
        tenant, wd, site = line.split("|")
        got = []
        for q in ("product manager", "product owner"):
            try:
                r = requests.post(f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs", headers={**UA, "Content-Type": "application/json"},
                                  data=_json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q}), timeout=20)
                if r.status_code != 200:
                    break
                print(f"workday ok: {tenant}.{wd}/{site} total={r.json().get('total')}")
                for j in r.json().get("jobPostings", []):
                    if roles.ROLE_RE.search(j.get("title") or ""):
                        url = f"https://{tenant}.{wd}.myworkdayjobs.com/{site}{j.get('externalPath', '')}"
                        got.append(S.job("Workday", j["title"], tenant.title(), j.get("locationsText") or "", "", url, url, ""))
            except Exception:
                break
        return got
    with ThreadPoolExecutor(8) as ex:
        for g in ex.map(one_wd, lines):
            out += g
    return out


def keka(slug):
    """Keka Hire career portals ({slug}.keka.com/careers): the portal's own public JSON, organisation id first."""
    import roles, re as _re
    info = _get(f"https://{slug}.keka.com/careers/api/organization/default/careerportalinfo")
    if not info:
        return []
    m = _re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", str(info))
    d = _get(f"https://{slug}.keka.com/careers/api/embedjobs/default/active/{m.group(0)}") if m else None
    out = []
    for j in (d if isinstance(d, list) else (d or {}).get("data") or (d or {}).get("jobs") or []):
        title = j.get("title") or j.get("jobTitle") or j.get("name") or ""
        if roles.ROLE_RE.search(title):
            loc = j.get("jobLocations") or j.get("location") or j.get("locations") or ""
            if isinstance(loc, list):
                loc = ", ".join(str(x.get("name") or x.get("city") or x) if isinstance(x, dict) else str(x) for x in loc)
            url = f"https://{slug}.keka.com/careers/jobdetails/{j.get('id')}"
            out.append(S.job("Keka", title, slug.title(), str(loc), S.strip_html(str(j.get("description") or ""))[:2000], url, url, ""))
    return out


def freshteam(slug):
    """Freshteam career pages ({slug}.freshteam.com/jobs): server-rendered list, job links /jobs/<id>/<slug>."""
    import roles, html as _h, re as _re
    try:
        r = requests.get(f"https://{slug}.freshteam.com/jobs", headers=UA, timeout=15)
    except Exception:
        return []
    out, seen = [], set()
    for href, inner in (_re.findall(r'<a[^>]+href="(/jobs/[^"?#]+)"[^>]*>(.*?)</a>', r.text, _re.S) if r.status_code == 200 else []):
        title = _re.sub(r"^\d+-?", "", href.rstrip("/").rsplit("/", 1)[-1]).replace("-", " ").title()
        if href in seen or not roles.ROLE_RE.search(title):
            continue
        seen.add(href)
        url = f"https://{slug}.freshteam.com{href}"
        out.append(S.job("Freshteam", title, slug.title(), "", "", url, url, ""))
    return out


def collect():
    sl = slugs()
    with ThreadPoolExecutor(12) as ex:
        res = list(ex.map(one, sl))
    jobs = [j for r in res for j in r]
    try:
        import bigco
        jobs += bigco.collect()
    except Exception as e:
        print(f"[warn] bigco failed: {e}", file=sys.stderr)
    try:
        jobs += workday()
    except Exception as e:
        print(f"[warn] workday failed: {e}", file=sys.stderr)
    print(f"portal ats (greenhouse/lever/ashby): {len(jobs)} jobs from {sum(1 for r in res if r)} of {len(sl)} companies")
    return jobs
