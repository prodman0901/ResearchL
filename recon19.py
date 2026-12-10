import json
from playwright.sync_api import sync_playwright
T={"cutshort":"https://cutshort.io/jobs/product-manager-jobs","instahyre":"https://www.instahyre.com/search-jobs/?job_type=0&search=product+manager",
   "iimjobs":"https://www.iimjobs.com/k/product-manager-jobs-1.html","hirist":"https://www.hirist.tech/search/product-manager.html"}
with sync_playwright() as pw:
    b=pw.chromium.launch()
    for k,u in T.items():
        pg=b.new_page(); xs=[]
        pg.on("response",lambda r,xs=xs: xs.append((r.status,r.request.method,r.url[:170])) if r.request.resource_type in("xhr","fetch") and "json" in r.headers.get("content-type","") else None)
        try:
            resp=pg.goto(u,wait_until="networkidle",timeout=45000); pg.wait_for_timeout(3000)
            print("LIVE",k,resp.status,pg.title()[:60],"|",pg.inner_text("body")[:180].replace("\n"," "),flush=True)
            print("LIVE",k,"XHR",xs[:8],flush=True)
            for st,m,url in xs:
                if st==200 and m=="GET" and any(x in url.lower() for x in("job","search","opening","position")):
                    print("LIVE",k,"JSON",url,pg.context.request.get(url).text()[:600].replace("\n"," "),flush=True); break
            print("LIVE",k,"A",pg.eval_on_selector_all("a[href]","e=>e.map(a=>a.href+' | '+a.innerText.trim().slice(0,50)).filter(x=>/job|opening/i.test(x)).slice(0,6)"),flush=True)
        except Exception as e: print("LIVE",k,"ERR",repr(e)[:150],flush=True)
        pg.close()
    b.close()
