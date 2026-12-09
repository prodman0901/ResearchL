from playwright.sync_api import sync_playwright
S={"DE":"https://www.make-it-in-germany.com/en/working-in-germany/job-listings","MT":"https://jobsplus.gov.mt/vacancy#","LV":"https://cvvp.nva.gov.lv/#/pub/",
   "SU":"https://www.startupjobs.com/","NL":"https://www.welcome-to-nl.nl/jobs/","SI":"https://www.ess.gov.si/iskalci-zaposlitve/#/","IS":"https://alfred.is/"}
with sync_playwright() as pw:
    b=pw.chromium.launch()
    for k,u in S.items():
        pg=b.new_page(); xs=[]
        pg.on("response",lambda r,xs=xs: xs.append((r.status,r.url[:140])) if r.request.resource_type in("xhr","fetch") and "json" in r.headers.get("content-type","") else None)
        try:
            r=pg.goto(u,wait_until="networkidle",timeout=45000); pg.wait_for_timeout(3000)
            print("LIVE",k,r.status,pg.title()[:60],"| body:",pg.inner_text("body")[:160].replace("\n"," "),flush=True)
            print("LIVE",k,"XHR",xs[:6],flush=True)
            print("LIVE",k,"A",pg.eval_on_selector_all("a[href]","e=>e.map(a=>a.href+' | '+a.innerText.trim().slice(0,40)).filter(x=>/job|vacanc|jobb|offer|position|stelle|darbs|delo/i.test(x)).slice(0,6)"),flush=True)
        except Exception as e: print("LIVE",k,"ERR",repr(e)[:150],flush=True)
        pg.close()
    b.close()
