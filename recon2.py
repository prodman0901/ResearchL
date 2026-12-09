"""One-off: render script-drawn job pages in a headless browser (free on the runner); report job links and JSON calls."""
import re, sys, json
from playwright.sync_api import sync_playwright
PAGES = {
 "LU": "https://jobs.workinluxembourg.com/offers?page=0",
 "LT": "https://jobs.workinlithuania.com/?sort=-created_at",
 "NL": "https://www.welcome-to-nl.nl/jobs/",
 "DE": "https://www.make-it-in-germany.com/en/working-in-germany/job-listings",
 "AT": "https://www.workinaustria.com/en/employees/jobs?tx_solr%5B38222%5D%5BresultsPerPage%5D=10",
 "DK": "https://workindenmark.jobnet.dk/find-job?Offset=0&SortValue=BestMatch&widk=true&SearchString=product%20manager",
 "SE": "https://jobs.workinsweden.com/jobs/?s=product+manager",
 "IE": "https://jobsireland.ie/search-jobs/description",
 "FI": "https://www.workinfinland.com/en/open-jobs/",
 "IS": "https://alfred.is/starfsleit?q=product",
 "SI": "https://www.ess.gov.si/iskalci-zaposlitve/",
}
JOBISH = re.compile(r"/(jobs?|offers?|vacanc\w*|stillinger?|stilling|jobb|tyo|darba|positions?|ads?|oferta|oferty|job-search|jobdetail|visit|detail|starf)[/\-_?=]", re.I)
with sync_playwright() as p:
    b = p.chromium.launch()
    for k, u in PAGES.items():
        pg = b.new_page(user_agent="Mozilla/5.0 (compatible; job-research/1.0)")
        js = []
        pg.on("response", lambda r: js.append((r.status, r.request.method, r.url)) if "json" in (r.headers.get("content-type") or "") else None)
        try:
            pg.goto(u, wait_until="networkidle", timeout=45000)
            pg.wait_for_timeout(2500)
        except Exception as e:
            print(f"## {k}: {str(e)[:100]}")
        links = pg.eval_on_selector_all("a[href]", "els => els.map(e => [e.href, (e.innerText||'').trim().slice(0,70)])")
        jl = [(h, t) for h, t in links if JOBISH.search(h) and t]
        print(f"## {k} rendered links={len(links)} jobish={len(jl)} json_calls={len(js)}")
        for h, t in jl[:3]:
            print(f"    LINK {h[:120]} | {t}")
        for s_, m, ju in js[:5]:
            print(f"    JSON {s_} {m} {ju[:150]}")
        pg.close()
    b.close()
