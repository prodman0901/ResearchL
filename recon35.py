import requests, json
H={"Content-Type":"application/json","Accept":"application/json"}
for fields in (["notice-title","winner-name"],["notice-title","winner-name","winner-email"],["notice-title","organisation-name-tenderer"],["notice-title","winner-owner-name"]):
    r=requests.post("https://api.ted.europa.eu/v3/notices/search",headers=H,json={"query":'notice-type=can-standard AND FT~"software"',"fields":fields,"limit":3,"page":1},timeout=40)
    print("TED",fields,r.status_code,r.text[:600].replace("\n"," "))
r=requests.get("https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages",params={"limit":3,"stages":"award"},timeout=40)
print("UK",r.status_code,r.text[:1500].replace("\n"," "))
r=requests.get("https://search.worldbank.org/api/v2/procnotices",params={"format":"json","rows":2,"notice_type":"Contract Award","qterm":"software"},timeout=40)
print("WB",r.status_code,r.text[:800].replace("\n"," "))
r=requests.get("https://gtr.ukri.org/gtr/api/projects",params={"q":"software","s":3},headers={"Accept":"application/json"},timeout=40)
print("GTR",r.status_code,r.text[:600].replace("\n"," "))
