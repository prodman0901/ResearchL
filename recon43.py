import time
from jobspy import scrape_jobs
qs=[("Product Manager","India"),("Product Manager","United Arab Emirates"),("Head of Product","Singapore"),("Strategy Manager","United Kingdom"),("Fractional CPO","Remote"),("Business Head","India")]
tot=0
for q,loc in qs:
    t=time.time()
    try:
        df=scrape_jobs(site_name=["linkedin"],search_term=q,location=loc,results_wanted=50,hours_old=72,verbose=0,linkedin_fetch_description=False)
        n=len(df); tot+=n
        print("R43",q,loc,n,f"{time.time()-t:.0f}s", list(df['title'][:2]))
    except Exception as e:
        print("R43 ERR",q,loc,str(e)[:150])
print("R43 total",tot)
