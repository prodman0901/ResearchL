"""One-off: how does each job page load? Prints a compact report (status, size, job-like links, embedded data hints)."""
import re, sys, json, requests
URLS = {
 "NL": "https://www.welcome-to-nl.nl/jobs/",
 "DE": "https://www.make-it-in-germany.com/en/working-in-germany/job-listings",
 "DK": "https://workindenmark.jobnet.dk/find-job?Offset=0&SortValue=BestMatch&widk=true&SearchString=product%20manager",
 "SE": "https://jobs.workinsweden.com/",
 "NO": "https://arbeidsplassen.nav.no/stillinger?q=product%20manager",
 "EE": "https://workinestonia.com/job/?job-s=product",
 "CY": "https://www.pescps.dl.mlsi.gov.cy/CPSWeb/",
 "MT": "https://jobsplus.gov.mt/vacancy",
 "SK": "https://www.upsvr.gov.sk/",
 "SI": "https://www.ess.gov.si/iskalci-zaposlitve/",
 "RO": "https://www.anofm.ro/",
 "PL": "https://oferty.praca.gov.pl/portal/strona-glowna",
 "PT": "https://iefponline.iefp.pt/IEFP/index2.jsp",
 "IE": "https://jobsireland.ie/search-jobs/description",
 "UK": "https://www.jobs.service.gov.uk/jobs/search?pageNumber=1",
 "STARTUPJOBS": "https://www.startupjobs.com/",
 "IS": "https://alfred.is/",
 "AT": "https://www.workinaustria.com/en/employees/jobs?tx_solr%5B38222%5D%5BresultsPerPage%5D=10",
 "LU": "https://jobs.workinluxembourg.com/offers?page=0",
 "LV": "https://cvvp.nva.gov.lv/",
 "LT": "https://jobs.workinlithuania.com/?sort=-created_at",
}
UA = {"User-Agent": "Mozilla/5.0 (compatible; job-research/1.0)", "Accept-Language": "en"}
JOBISH = re.compile(r"/(jobs?|offers?|vacanc\w*|stillinger?|stilling|jobb|tyo|darba|positions?|ads?|oferta|oferty|vaga|job-search|jobdetail|visit)[/\-_?=]", re.I)
for k, u in URLS.items():
    try:
        r = requests.get(u, headers=UA, timeout=25)
    except Exception as e:
        print(f"## {k}: FAILED {str(e)[:100]}"); continue
    t = r.text
    hrefs = re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', t, re.S)
    jl = [(h, re.sub(r"<[^>]+>|\s+", " ", x).strip()[:70]) for h, x in hrefs if JOBISH.search(h)]
    hints = [n for n, p in (("__NEXT_DATA__", "__NEXT_DATA__"), ("inertia/data-page", "data-page="), ("ld+json", "application/ld+json"),
                           ("JobPosting", "JobPosting"), ("/api/", "/api/"), ("angular", "ng-app|ng-version"), ("react-root", "id=\"root\"|id=\"__next\""),
                           ("solr", "tx_solr")) if re.search(p, t)]
    apis = sorted(set(re.findall(r'["\'(](/(?:[a-z0-9_.-]+/)*api/[A-Za-z0-9_/.-]*)', t)))[:5]
    print(f"## {k} {r.status_code} {len(t)}B final={r.url[:90]} jobish_links={len(jl)} hints={hints} apis={apis}")
    for h, x in jl[:4]:
        print(f"    {h[:110]} | {x}")
