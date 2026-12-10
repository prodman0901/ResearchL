import requests, re, json, concurrent.futures as cf
H={"User-Agent":"Mozilla/5.0 (compatible; job-search-script)"}
names="razorpay cred meesho groww zepto phonepe swiggy slice jupiter fampay unacademy cars24 spinny urbancompany lenskart nykaa boat pharmeasy innovaccer zetwerk eruditus upgrad vedantu physicswallah byjus acko digit policybazaar paytm mobikwik bharatpe khatabook okcredit jar kuvera zerodha smallcase dunzo rapido ola ather yulu bounce vahan darwinbox leadsquared yellowai gupshup exotel kissflow zoho freshworks capillary mfine practo cure cult healthifyme innovaccer".split()
def keka(n):
    try:
        r=requests.get(f"https://{n}.keka.com/careers/",headers=H,timeout=10); return n,r.status_code,len(r.text)
    except Exception as e: return n,0,0
def fteam(n):
    try:
        r=requests.get(f"https://{n}.freshteam.com/jobs",headers=H,timeout=10); return n,r.status_code,len(r.text)
    except Exception: return n,0,0
def smart(n):
    try:
        r=requests.get(f"https://api.smartrecruiters.com/v1/companies/{n}/postings?limit=1",headers=H,timeout=10); return n,r.status_code,(r.json().get("totalFound") if r.status_code==200 else 0)
    except Exception: return n,0,0
def wk(n):
    try:
        r=requests.get(f"https://apply.workable.com/api/v1/widget/accounts/{n}",headers=H,timeout=10); return n,r.status_code,len(r.json().get("jobs",[])) if r.status_code==200 else 0
    except Exception: return n,0,0
def rc(n):
    try:
        r=requests.get(f"https://{n}.recruitee.com/api/offers/",headers=H,timeout=10); return n,r.status_code,len(r.json().get("offers",[])) if r.status_code==200 else 0
    except Exception: return n,0,0
for fn in (keka,fteam,smart,wk,rc):
    with cf.ThreadPoolExecutor(20) as ex: res=list(ex.map(fn,names))
    ok=[x for x in res if x[1]==200 and x[2]]
    print("LIVE",fn.__name__,len(ok),"of",len(names),ok[:25],flush=True)
# Keka page structure for first hit
for n,sc,_ in [keka(x) for x in names]:
    if sc==200:
        r=requests.get(f"https://{n}.keka.com/careers/",headers=H,timeout=15)
        print("LIVE keka sample",n,re.findall(r'(?:api|embedjobs|jobs)[^"\'\s]{0,100}',r.text)[:8],flush=True)
        break
