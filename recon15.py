import json
from playwright.sync_api import sync_playwright
T={"keka-jupiter":"https://jupiter.keka.com/careers/","keka-fampay":"https://fampay.keka.com/careers/","keka-cars24":"https://cars24.keka.com/careers/","ft-zetwerk":"https://zetwerk.freshteam.com/jobs"}
with sync_playwright() as pw:
    b=pw.chromium.launch()
    for k,u in T.items():
        pg=b.new_page(); xs=[]
        pg.on("response",lambda r,xs=xs: xs.append((r.status,r.url[:150],r.request.method)) if r.request.resource_type in("xhr","fetch") else None)
        try:
            pg.goto(u,wait_until="networkidle",timeout=45000); pg.wait_for_timeout(3000)
            print("LIVE",k,"XHR",xs[:8],flush=True)
            print("LIVE",k,"body",pg.inner_text("body")[:300].replace("\n"," | "),flush=True)
            for st,url,m in xs:
                if st==200 and any(x in url for x in("job","career","opening","posting")) :
                    try:
                        d=pg.context.request.get(url).text()[:700]; print("LIVE",k,"JSON",url[:120],d.replace("\n"," "),flush=True); break
                    except Exception as e: print("LIVE",k,"err",e)
        except Exception as e: print("LIVE",k,"ERR",repr(e)[:150],flush=True)
        pg.close()
    b.close()
