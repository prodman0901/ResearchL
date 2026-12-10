from playwright.sync_api import sync_playwright
import json
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(user_agent="Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36")
    seen=[]
    def on(r):
        if r.request.resource_type in("xhr","fetch"):
            try: body=r.text()[:600]
            except Exception: body=""
            seen.append((r.status,r.request.method,r.url[:200],r.request.post_data and r.request.post_data[:200],body))
    pg.on("response",on)
    for u in ["https://navi.turbohire.co/dashboardv2?orgId=3e818601-0baa-429c-b6f8-4b21903ae0e6&type=0"]:
        pg.goto(u,timeout=60000); pg.wait_for_timeout(9000)
        print("TH title",pg.title(),flush=True)
        print("TH text",pg.inner_text("body")[:1200].replace("\n"," | "),flush=True)
    for s in seen: print("TH XHR",s,flush=True)
    b.close()
