import json, re, sys
import portals as P
for fn, a in ((P.arbeidsplassen,(["product manager"],)),(P.workinsweden,(["product manager"],)),(P.workinestonia,(["product manager"],)),
              (P.workinlithuania,()),(P.jobsireland,()),(P.workinfinland,())):
    try:
        o = fn(*a); print("LIVE", fn.__name__, len(o), [(j["title"], j["company"]) for j in o[:3]], flush=True)
    except Exception as e:
        print("LIVE", fn.__name__, "ERR", e, flush=True)
from playwright.sync_api import sync_playwright
SITES = {"LU": "https://jobs.workinluxembourg.com/offers?page=0",
         "DK": "https://workindenmark.jobnet.dk/find-job?SearchString=product%20manager",
         "AT": "https://www.workinaustria.com/en/employees/jobs?tx_solr%5B38222%5D%5BresultsPerPage%5D=10"}
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for k, u in SITES.items():
        pg = b.new_page(); seen = []
        def on(r, seen=seen):
            ct = r.headers.get("content-type", "")
            if "json" in ct and r.request.resource_type in ("xhr", "fetch"):
                try: body = r.text()[:600]
                except Exception: body = ""
                seen.append((r.request.method, r.url, r.status, dict(r.request.headers).get("authorization", "")[:30], r.request.post_data, body))
        pg.on("response", on)
        try: pg.goto(u, wait_until="networkidle", timeout=45000)
        except Exception as e: print(k, "goto", e)
        pg.wait_for_timeout(4000)
        print(k, "XHR", len(seen), "html", len(pg.content()))
        for s in seen[:8]: print(k, "  ", s, flush=True)
        links = pg.eval_on_selector_all("a[href]", "e=>e.map(a=>a.href).filter(h=>/offer|job|vacanc/i.test(h)).slice(0,6)")
        print(k, "LINKS", links, flush=True)
    b.close()
