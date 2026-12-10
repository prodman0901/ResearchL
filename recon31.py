import requests, json
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36","Accept":"application/json"}
def t(name,url,**kw):
    try:
        r=requests.get(url,headers=UA,timeout=25,**kw); print("API",name,r.status_code,len(r.text),r.text[:250].replace("\n"," "),flush=True)
    except Exception as e: print("API",name,"err",type(e).__name__,flush=True)
t("arbeitnow","https://www.arbeitnow.com/api/job-board-api")
t("jobtech-se","https://jobsearch.api.jobtechdev.se/search",params={"q":"product manager","limit":5})
t("remotive","https://remotive.com/api/remote-jobs",params={"search":"product manager","limit":5})
t("remoteok","https://remoteok.com/api")
t("himalayas","https://himalayas.app/jobs/api",params={"limit":5})
t("justjoin","https://api.justjoin.it/v2/user-offers",params={"categories":"product-management","perPage":5})
t("wwr-rss","https://weworkremotely.com/categories/remote-product-jobs.rss")
t("jobicy","https://jobicy.com/api/v2/remote-jobs",params={"count":5,"tag":"product manager"})
t("themuse","https://www.themuse.com/api/public/jobs",params={"category":"Product Management","page":1})
t("nofluff","https://nofluffjobs.com/api/posting",params={"category":"product-management"})
t("jobbank-ca","https://www.jobbank.gc.ca/jobsearch/jobsearch?searchstring=product+manager&locationstring=")
t("workingnomads","https://www.workingnomads.com/api/exposed_jobs/")
t("usajobs-skip","https://example.invalid")
