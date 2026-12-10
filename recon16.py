import ats
for sl in ("jupiter","cars24","fampay","zetwerk","swiggy","freshworks"):
    for fn in (ats.keka, ats.freshteam):
        try:
            o=fn(sl); print("LIVE",fn.__name__,sl,len(o),[(j["title"],j["location"]) for j in o[:3]],flush=True)
        except Exception as e: print("LIVE",fn.__name__,sl,"ERR",repr(e),flush=True)
import requests,re
r=requests.get("https://jupiter.keka.com/careers/api/organization/default/careerportalinfo",timeout=15); print("LIVE info",r.status_code,r.text[:300],flush=True)
m=re.search(r"[0-9a-f]{8}-[0-9a-f-]{27}",r.text)
if m:
    r=requests.get(f"https://jupiter.keka.com/careers/api/embedjobs/default/active/{m.group(0)}",timeout=15); print("LIVE active",r.status_code,r.text[:500],flush=True)
