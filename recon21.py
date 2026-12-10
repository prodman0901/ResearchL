from playwright.sync_api import sync_playwright
T={"pracuj":"https://www.pracuj.pl/praca/product%20manager;kw","justjoinit":"https://justjoin.it/job-offers/all-locations/product-manager","nofluff":"https://nofluffjobs.com/pl/praca-zdalna/product-manager",
"infojobs":"https://www.infojobs.net/ofertas-trabajo?keyword=product%20manager","irishjobs":"https://www.irishjobs.ie/jobs/product-manager","reed":"https://www.reed.co.uk/jobs/product-manager-jobs",
"totaljobs":"https://www.totaljobs.com/jobs/product-manager","stepstone":"https://www.stepstone.de/jobs/product-manager","seek":"https://www.seek.com.au/product-manager-jobs",
"jobstreet":"https://sg.jobstreet.com/product-manager-jobs","nodeflair":"https://www.nodeflair.com/jobs?query=product%20manager","thehub":"https://thehub.io/jobs?search=product%20manager",
"landingjobs":"https://landing.jobs/jobs?q=product+manager","builtin":"https://builtin.com/jobs?search=product+manager","eluta":"https://www.eluta.ca/search?q=product+manager",
"jobbank":"https://www.jobbank.gc.ca/jobsearch/jobsearch?searchstring=product+manager","apec":"https://www.apec.fr/candidat/recherche-emploi.html/emploi?motsCles=product%20manager",
"wttj":"https://www.welcometothejungle.com/en/jobs?query=product%20manager","naukrigulf":"https://www.naukrigulf.com/product-manager-jobs","bayt":"https://www.bayt.com/en/uae/jobs/product-manager-jobs/"}
with sync_playwright() as pw:
    b=pw.chromium.launch()
    for k,u in T.items():
        pg=b.new_page(); xs=[]
        pg.on("response",lambda r,xs=xs: xs.append((r.status,r.url[:110])) if r.request.resource_type in("xhr","fetch") and "json" in r.headers.get("content-type","") and any(w in r.url.lower() for w in("job","offer","search","vacan")) else None)
        try:
            r=pg.goto(u,wait_until="domcontentloaded",timeout=35000); pg.wait_for_timeout(5000)
            body=pg.inner_text("body")[:110].replace("\n"," ")
            n=len(pg.query_selector_all("a[href*='job'], a[href*='oferta'], a[href*='emploi'], a[href*='vacan'], a[href*='stelle']"))
            print("LIVE",k,r.status,"links",n,"|",body,"| xhr",xs[:2],flush=True)
        except Exception as e: print("LIVE",k,"ERR",repr(e)[:80],flush=True)
        pg.close()
    b.close()
