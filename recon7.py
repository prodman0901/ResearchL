import json
from playwright.sync_api import sync_playwright
def show(tag, x): print(tag, str(x)[:1800].replace("\n"," "), flush=True)
def grab(b, url, pat, wait=4000):
    pg = b.new_page(); got=[]
    def on(r):
        if pat in r.url and r.status==200:
            try: got.append((r.url, r.request.headers, r.json()))
            except Exception: pass
    pg.on("response", on)
    try: pg.goto(url, wait_until="networkidle", timeout=45000)
    except Exception as e: show("goto", e)
    pg.wait_for_timeout(wait); return pg, got
with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg, got = grab(b, "https://jobs.workinluxembourg.com/offers?page=1", "/api/job-boards/offers")
    for u,h,d in got[:1]:
        show("LU url", u); show("LU hdr", {k:v for k,v in h.items() if k not in("user-agent","accept-encoding")})
        show("LU total", {k:v for k,v in d.items() if k!="content"}); show("LU item", json.dumps(d["content"][0]))
    pg, got = grab(b, "https://workindenmark.jobnet.dk/find-job?SearchString=product%20manager", "FindJob/Search")
    for u,h,d in got[:1]:
        show("DK url", u); show("DK hdr", {k:v for k,v in h.items() if k not in("user-agent","accept-encoding")})
        show("DK total", {k:v for k,v in d.items() if k!="jobAds"}); show("DK item", json.dumps(d["jobAds"][0]))
    pg, got = grab(b, "https://workinestonia.com/job/?job-s=product", "", 6000)
    show("EE body", pg.inner_text("body")[:1200])
    show("EE a", pg.eval_on_selector_all("a[href]", "e=>e.map(a=>a.href).filter(h=>h.startsWith('http')&&!h.includes('workinestonia.com/')).slice(0,10)"))
    b.close()
