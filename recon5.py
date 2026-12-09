import requests, re, json
H={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36","Accept":"application/json, text/plain, */*","Accept-Language":"en"}
def t(tag,url,**kw):
    try:
        r=requests.get(url,headers={**H,**kw.pop("h",{})},timeout=30,**kw); print(tag,r.status_code,len(r.text),r.text[:500].replace("\n"," "),flush=True); return r
    except Exception as e: print(tag,"ERR",e,flush=True)
t("LU-plain","https://jobs.workinluxembourg.com/api/job-boards/offers?page=0")
t("LU-ref","https://jobs.workinluxembourg.com/api/job-boards/offers?page=0",h={"Referer":"https://jobs.workinluxembourg.com/offers"})
t("LU-size","https://jobs.workinluxembourg.com/api/job-boards/offers?page=0&size=50&sort=publicationDate,desc")
t("LU-q","https://jobs.workinluxembourg.com/api/job-boards/offers?page=0&search=product%20manager")
s=requests.Session(); s.headers.update(H)
r=s.get("https://workindenmark.jobnet.dk/find-job",timeout=30); print("DK cookies",list(s.cookies.keys()),r.status_code)
for u in ("https://workindenmark.jobnet.dk/bff/FindJob/Search?resultsPerPage=10&pageNumber=1&orderType=BestMatch&kmRadius=50&searchString=product%20manager",):
    r=s.get(u,headers={"Referer":"https://workindenmark.jobnet.dk/find-job"}); print("DK",r.status_code,r.text[:400].replace("\n"," "))
r=t("EE","https://workinestonia.com/job/?job-s=product")
if r: print("EE links",re.findall(r'https?://[^"\s]+(?:vacanc|job)[^"\s]*',r.text)[:8])
t("AT","https://api.workinaustria.com/en/employees/jobs?tx_solr%5Baction%5D=results&tx_solr%5Bcontroller%5D=Search&tx_solr%5Bcuid%5D=38222&type=7383&tx_solr%5Bpage%5D=1&tx_solr%5Bq%5D=product")
