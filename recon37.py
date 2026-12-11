import requests, json
H={"Content-Type":"application/json","Accept":"application/json"}
r=requests.post("https://api.ted.europa.eu/v3/notices/search",headers=H,json={"query":'notice-type=can-standard AND FT~"software"',"fields":["notice-title","tendering-party-name","organisation-email-tenderer","winner-selection-status"],"limit":2,"page":1},timeout=40)
n=r.json().get("notices",[])
for x in n: print("R37 TED",json.dumps({k:v for k,v in x.items() if k!="links"})[:700])
r=requests.get("https://search.worldbank.org/api/v2/procnotices",params={"format":"json","rows":2,"notice_type":"Contract Award","qterm":"software"},timeout=40)
for x in list(r.json().get("procnotices",{}).values() if isinstance(r.json().get("procnotices"),dict) else r.json().get("procnotices",[]))[:2]:
    import re
    print("R37 WB",re.sub(r"<[^>]+>"," ",x.get("notice_text",""))[:900].replace("\n"," "))
r=requests.get("https://gtr.ukri.org/gtr/api/projects",params={"q":"software","s":10},headers={"Accept":"application/json"},timeout=40)
j=r.json(); print("R37 GTR keys",list(j.keys())); 
p=(j.get("project") or [{}])[0]; print("R37 GTR project",json.dumps(p)[:600])
r=requests.get("https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages",params={"limit":20,"stages":"award"},timeout=40)
rel=[x for x in r.json().get("releases",[]) if x.get("awards")][:1]
print("R37 UK",json.dumps(rel)[:1500])
