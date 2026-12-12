import requests, json, re
H={"Accept":"application/json","Content-Type":"application/json"}
# World Bank: which fields exist on a procurement notice, and do any hold emails?
d=requests.get("https://search.worldbank.org/api/v2/procnotices",params={"format":"json","rows":40,"qterm":"software","notice_type":"Invitation for Bids"},timeout=40).json()
pn=d.get("procnotices") or []
pn=list(pn.values()) if isinstance(pn,dict) else pn
print("R47 WB fields:",sorted(pn[0].keys()) if pn else "none")
em=0
for n in pn:
    t=json.dumps(n)
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+",t): em+=1
print("R47 WB notices with an email anywhere:",em,"of",len(pn))
for n in pn[:3]: print("R47 WB sample:",n.get("bid_description","")[:80],"|",n.get("contact_name"),"|",n.get("contact_email"),"|",n.get("contact_address"),"|",n.get("url"))
# TED: candidate buyer-contact fields
for f in ["buyer-contact-email","organisation-email-buyer","buyer-email","organisation-email-mainbuyer","buyer-contact-point","organisation-contact-point-buyer"]:
    r=requests.post("https://api.ted.europa.eu/v3/notices/search",headers=H,json={"query":'notice-type=cn-standard AND publication-date>=20260901 AND FT~"software"',"fields":["notice-title",f],"limit":20,"page":1},timeout=40)
    ok=r.status_code==200
    n=r.json().get("notices",[]) if ok else []
    have=sum(1 for x in n if x.get(f))
    print("R47 TED",f,r.status_code,"with value",have,"of",len(n), (str(n[0].get(f))[:80] if n and n[0].get(f) else r.text[:100] if not ok else ""))
