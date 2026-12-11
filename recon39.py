import csv, devleads
rows=[r for fn in ("tender_portals.csv",) for r in csv.DictReader(open(fn)) if r["Country"]=="Saint Lucia"]
print("R39 portals",[(r["Portal_Name"],r["Portal_URL"]) for r in rows])
import requests,re
for r in rows:
    try:
        x=requests.get(r["Portal_URL"],headers={"User-Agent":"Mozilla/5.0 (compatible; tender-research)"},timeout=30)
        links=re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>',x.text,re.S|re.I)
        print("R39",r["Portal_URL"],x.status_code,len(x.text),"links",len(links),"has880", "tenders/view/880" in x.text)
        print("R39 sample",[ (h,re.sub(r"<[^>]+>","",t).strip()[:60]) for h,t in links if "view" in h][:8])
    except Exception as e: print("R39 err",r["Portal_URL"],str(e)[:100])
got=devleads.portal_tenders()
print("R39 total",len(got))
print("R39 saint lucia",[(l["text"][:80],l["url"],l["email"]) for l in got if l["country"]=="Saint Lucia"])
