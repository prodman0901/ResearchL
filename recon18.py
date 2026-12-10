from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b=pw.chromium.launch()
    for u in ["https://mahindra.darwinbox.in/ms/candidate/careers","https://tatamotors.darwinbox.in/ms/candidate/careers"]:
        pg=b.new_page(); xs=[]
        pg.on("response",lambda r,xs=xs: xs.append((r.status,r.request.method,r.url[:150])) if r.request.resource_type in("xhr","fetch") else None)
        try:
            pg.goto(u,wait_until="domcontentloaded",timeout=40000); pg.wait_for_timeout(9000)
            print("LIVE",u.split("/")[2],"final",pg.url[:100],"|",pg.inner_text("body")[:200].replace("\n"," "),flush=True)
            print("LIVE XHR",xs[:12],flush=True)
            for st,m,url in xs:
                if st==200 and any(x in url.lower() for x in("job","career","opening","vacanc")):
                    print("LIVE JSON",url,pg.context.request.get(url).text()[:500].replace("\n"," "),flush=True); break
        except Exception as e: print("LIVE ERR",repr(e)[:120],flush=True)
        pg.close()
    b.close()
