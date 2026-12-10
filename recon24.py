import portals as P, requests, json
from collections import Counter
o=P.bigco_sites(["product manager"])
print("LIVE bigco",len(o),dict(Counter(j["source"] for j in o)),flush=True)
for j in o[:12]: print("LIVE",j["source"],j["title"],j["url"][-60:],flush=True)
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"}
for u in ["https://apply.careers.microsoft.com/api/pcsx/search?domain=microsoft.com&query=product%20manager&location=India&start=0&sort_by=distance",
          "https://gcsservices.careers.microsoft.com/search/api/v1/search?q=product%20manager&lc=India&l=en_us&pg=1&pgSz=20&o=Relevance&flt=true"]:
    try:
        r=requests.get(u,headers=UA,timeout=25); print("MS",r.status_code,r.text[:300].replace("\n"," "),flush=True)
    except Exception as e: print("MS err",e,flush=True)
