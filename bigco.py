"""Big-company career feeds that publish their own public JSON: Amazon, Eightfold-hosted career sites (Microsoft, Amex, PayPal,
Netflix ...). Workday tenants live in workday_companies.txt (ats.py). Each source returns [] on any failure."""
import re, sys
import requests
import roles
import sources as S

UA = {"User-Agent": "Mozilla/5.0 (compatible; job-search-script)"}
EIGHTFOLD = [  # (host, domain) of the company's Eightfold career site; wrong ones simply return nothing
    ("apply.careers.microsoft.com", "microsoft.com"), ("aexp.eightfold.ai", "aexp.com"), ("paypal.eightfold.ai", "paypal.com"),
    ("explore.jobs.netflix.net", "netflix.com"), ("jobs.nutanix.com", "nutanix.com"), ("careers.micron.com", "micron.com"),
    ("careers.qualcomm.com", "qualcomm.com"), ("netapp.eightfold.ai", "netapp.com"), ("johndeere.eightfold.ai", "deere.com"), ("astrazeneca.eightfold.ai", "astrazeneca.com"), ("eightfold.ai", "wellsfargo.com"), ("fmr.eightfold.ai", "fmr.com"),
    ("careers.wellsfargo.com", "wellsfargo.com"), ("vanguard.eightfold.ai", "vanguard.com"), ("hpe.eightfold.ai", "hpe.com"),
    ("walmart.eightfold.ai", "walmart.com"), ("starbucks.eightfold.ai", "starbucks.com"), ("capitalone.eightfold.ai", "capitalone.com"),
]
INDIA_Q = ("India", "Hyderabad", "Bengaluru", "Mumbai", "Pune", "Gurugram")


def _j(url, **kw):
    try:
        r = requests.get(url, headers=UA, timeout=20, **kw)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def amazon():
    out = []
    for q in ("product manager", "technical program manager", "product owner"):
        for loc in ("India", ""):
            d = _j("https://www.amazon.jobs/en/search.json", params={"base_query": q, "loc_query": loc, "result_limit": 50, "sort": "recent"})
            for j in (d or {}).get("jobs", []):
                t = j.get("title") or ""
                if roles.ROLE_RE.search(t):
                    url = "https://www.amazon.jobs" + (j.get("job_path") or "")
                    out.append(S.job("Amazon Jobs", t, "Amazon", j.get("normalized_location") or j.get("location") or "", "", url, url, ""))
    return out


def eightfold():
    out = []
    for host, dom in EIGHTFOLD:
        for q in ("product manager", "product owner"):
            d = _j(f"https://{host}/api/apply/v2/jobs", params={"domain": dom, "query": q, "start": 0, "num": 30})
            for j in (d or {}).get("positions", []):
                t = j.get("name") or ""
                if roles.ROLE_RE.search(t):
                    url = j.get("canonicalPositionUrl") or f"https://{host}/careers/job/{j.get('id')}"
                    loc = ", ".join(j.get("locations") or []) if isinstance(j.get("locations"), list) else (j.get("location") or "")
                    out.append(S.job("Eightfold", t, dom.split(".")[0].title(), loc, S.strip_html(j.get("job_description") or "")[:1500], url, url, ""))
    return out


def microsoft():
    out = []
    for q in ("product manager", "product owner", "technical program manager"):
        for start in (0, 10, 20):
            d = _j("https://apply.careers.microsoft.com/api/pcsx/search", params={"domain": "microsoft.com", "query": q, "location": "India", "start": start, "sort_by": "distance"})
            pos = ((d or {}).get("data") or {}).get("positions") or []
            if not pos:
                break
            for j in pos:
                t = j.get("name") or ""
                if roles.ROLE_RE.search(t):
                    url = f"https://apply.careers.microsoft.com/careers/job/{j.get('id')}"
                    out.append(S.job("Microsoft Careers", t, "Microsoft", ", ".join(j.get("locations") or []), "", url, url, ""))
    return list({j["url"]: j for j in out}.values())


def oracle_hcm():
    """Oracle Recruiting Cloud career sites (JPMorgan, BNY, Nokia, Honeywell, Kotak ...): the site's own public requisitions API."""
    out = []
    try:
        lines = [l.strip().split("|") for l in open("oracle_hcm.txt") if "|" in l and not l.startswith("#")]
    except OSError:
        return out
    for host, comp in lines:
        done = False
        for site in ("CX_1001", "CX_1", "CX_2001", "CX_1002", "CX"):
            for q in ("product manager", "product owner"):
                d = _j(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions", params={
                    "onlyData": "true", "expand": "requisitionList.secondaryLocations",
                    "finder": f'findReqs;siteNumber={site},facetsList=LOCATIONS,limit=25,keyword="{q}",sortBy=POSTING_DATES_DESC'})
                items = ((d or {}).get("items") or [{}])[0].get("requisitionList") or []
                if d is not None:
                    done = True
                for j in items:
                    t = j.get("Title") or ""
                    if roles.ROLE_RE.search(t):
                        url = f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{j.get('Id')}"
                        out.append(S.job("Oracle HCM", t, comp, j.get("PrimaryLocation") or "", "", url, url, ""))
            if done:
                print(f"oracle hcm ok: {host} site={site}")
                break
    return list({j["url"]: j for j in out}.values())


def collect():
    jobs = []
    for fn in (amazon, eightfold, microsoft, oracle_hcm):
        try:
            got = fn()
        except Exception as e:
            print(f"[warn] bigco.{fn.__name__} failed: {e}", file=sys.stderr); got = []
        print(f"portal bigco.{fn.__name__}: {len(got)} jobs")
        jobs += got
    return jobs
