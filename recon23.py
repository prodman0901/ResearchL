import re, requests, sys
from playwright.sync_api import sync_playwright
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
for u in ["https://www.wellsfargojobs.com/en/jobs/?search=product+manager&country=India",
          "https://jobs.apple.com/en-in/search?location=india-INDC&search=product%20manager",
          "https://apply.careers.microsoft.com/api/apply/v2/jobs?domain=microsoft.com&query=product%20manager&location=India&start=0&num=10"]:
    try:
        r=requests.get(u,headers=UA,timeout=25); print("REQ",r.status_code,len(r.text),u[:60],flush=True)
        t=r.text
        print("  anchors",re.findall(r'href="(/en/jobs/[^"]{5,90})"',t)[:5], "apple", re.findall(r'/en-in/details/[^"\\]+',t)[:5],"ms",t[:200] if 'microsoft' in u else "",flush=True)
    except Exception as e: print("REQ err",e,flush=True)
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(user_agent=UA["User-Agent"])
    seen=[]
    pg.on("response",lambda r:seen.append((r.status,r.url[:140])) if any(k in r.url for k in ("api","json","search","jobs")) and r.request.resource_type in("xhr","fetch") else None)
    for u in ["https://www.wellsfargojobs.com/en/jobs/?search=product+manager&country=India","https://jobs.apple.com/en-in/search?location=india-INDC&search=product%20manager"]:
        try:
            pg.goto(u,timeout=45000); pg.wait_for_timeout(6000)
            h=pg.content(); print("BROWSER",len(h),pg.title(),flush=True)
            print("  links",[a for a in pg.eval_on_selector_all("a","els=>els.map(e=>e.href+' | '+e.innerText.trim().slice(0,60))") if re.search(r"/jobs/|/details/",a)][:8],flush=True)
        except Exception as e: print("BROWSER err",e,flush=True)
    for s in seen[:25]: print("XHR",s,flush=True)
    b.close()
