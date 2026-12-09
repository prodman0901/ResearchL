import portals as P, requests, re
ts=["product manager","technical product manager"]
for fn,a in ((P.workindenmark_browser,(ts,)),(P.workinestonia_browser,(ts,))):
    try:
        o=fn(*a); print("LIVE",fn.__name__,len(o),[(j["title"],j["company"],j["url"][:60]) for j in o[:4]],flush=True)
    except Exception as e: print("LIVE",fn.__name__,"ERR",repr(e),flush=True)
H={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
r=requests.get("https://www.jobs.service.gov.uk/jobs/search",params={"q":"product manager","pageNumber":1},headers=H,timeout=30)
print("LIVE UK plain",r.status_code,len(r.text),flush=True)
if r.status_code==200: print("LIVE UK html",re.sub(r"\s+"," ",r.text[r.text.find("<ul"):][:100]), re.findall(r'<a[^>]+href="([^"]*/jobs/view[^"]*)"[^>]*>([^<]+)',r.text)[:5],flush=True)
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b=pw.chromium.launch(); pg=b.new_page()
    try:
        resp=pg.goto("https://www.jobs.service.gov.uk/jobs/search?q=product+manager&pageNumber=1",wait_until="domcontentloaded",timeout=40000)
        print("LIVE UK browser",resp.status,flush=True)
        print("LIVE UK anchors",pg.eval_on_selector_all("a[href*='/jobs/']","e=>e.map(a=>a.href+' | '+a.innerText.trim().slice(0,70)).slice(0,12)"),flush=True)
        print("LIVE UK card",pg.evaluate("()=>{const a=[...document.querySelectorAll('a')].find(a=>/product/i.test(a.innerText));return a?a.closest('li,article,div').innerText.slice(0,300):''}").replace("\n"," | "),flush=True)
    except Exception as e: print("LIVE UK ERR",repr(e),flush=True)
    b.close()
