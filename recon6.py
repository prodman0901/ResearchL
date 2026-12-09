import json
from playwright.sync_api import sync_playwright
def show(tag, x): print(tag, str(x)[:900].replace("\n"," "), flush=True)
with sync_playwright() as pw:
    b = pw.chromium.launch(); 
    pg = b.new_page(); pg.goto("https://jobs.workinluxembourg.com/offers", wait_until="networkidle", timeout=45000)
    for u in ("/api/job-boards/offers?page=0","/api/job-boards/offers?page=1&size=50"):
        show("LU "+u, pg.evaluate("u=>fetch(u).then(r=>r.status+' '+r.headers.get('content-type')).catch(e=>String(e))", u))
    d = pg.evaluate("fetch('/api/job-boards/offers?page=0').then(r=>r.json())")
    show("LU keys", list(d.keys())); c=d["content"][0]; show("LU item", json.dumps(c)[:1500]); show("LU totals", {k:v for k,v in d.items() if k!="content"})
    pg2 = b.new_page(); pg2.goto("https://workindenmark.jobnet.dk/find-job", wait_until="networkidle", timeout=45000)
    r = pg2.evaluate("fetch('/bff/FindJob/Search?resultsPerPage=20&pageNumber=1&orderType=BestMatch&kmRadius=50&searchString=product%20manager').then(async r=>r.status+' '+(await r.text()).slice(0,1500))")
    show("DK", r)
    pg3 = b.new_page(); xs=[]
    pg3.on("response", lambda r: xs.append((r.url, r.status, r.headers.get("content-type",""))) if r.request.resource_type in ("xhr","fetch") else None)
    pg3.goto("https://workinestonia.com/job/?job-s=product", wait_until="networkidle", timeout=45000); pg3.wait_for_timeout(4000)
    show("EE xhr", xs)
    show("EE links", pg3.eval_on_selector_all("a[href]", "e=>e.map(a=>a.href).filter(h=>!h.includes('workinestonia.com/job')&&h.startsWith('http')).slice(0,10)"))
    show("EE jobanchors", pg3.eval_on_selector_all("a[href*='/job/']", "e=>e.map(a=>a.href+' | '+a.innerText.slice(0,60)).slice(0,10)"))
    b.close()
