import ats
w=ats.workday(); print("LIVE workday",len(w),[(j["title"],j["company"]) for j in w[:6]],flush=True)
for sl in ("fampay","jupiter","cars24","zetwerk"): pass
from playwright.sync_api import sync_playwright
T={"darwinbox":["https://mahindra.darwinbox.in/ms/candidate/careers","https://tatamotors.darwinbox.in/ms/candidate/careers","https://hdfcbank.darwinbox.in/ms/candidate/careers"],
   "zoho":["https://zohocorp.zohorecruit.com/jobs/Careers","https://zoho.zohorecruit.in/jobs/Careers","https://careers.zohorecruit.com/jobs/Careers"]}
with sync_playwright() as pw:
    b=pw.chromium.launch()
    for k,us in T.items():
        for u in us:
            pg=b.new_page(); xs=[]
            pg.on("response",lambda r,xs=xs: xs.append((r.status,r.url[:140],r.request.method)) if r.request.resource_type in("xhr","fetch") and "json" in r.headers.get("content-type","") else None)
            try:
                resp=pg.goto(u,wait_until="networkidle",timeout=40000); pg.wait_for_timeout(2500)
                print("LIVE",k,u.split("/")[2],resp.status,"|",pg.inner_text("body")[:140].replace("\n"," "),flush=True)
                print("LIVE",k,"XHR",xs[:6],flush=True)
            except Exception as e: print("LIVE",k,u.split("/")[2],"ERR",repr(e)[:100],flush=True)
            pg.close()
    b.close()
