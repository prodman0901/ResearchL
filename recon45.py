import requests, re
H={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36","Accept-Language":"en"}
urls={
 "hashtag_hiring":"https://www.linkedin.com/feed/hashtag/hiring/",
 "hashtag_pm":"https://www.linkedin.com/feed/hashtag/productmanager/",
 "company_posts":"https://www.linkedin.com/company/microsoft/posts/",
 "pulse_topic":"https://www.linkedin.com/pulse/topics/product-management-s1573/",
 "jobs_guest_api":"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=product%20manager&location=India&start=0",
 "content_search":"https://www.linkedin.com/search/results/content/?keywords=hiring%20product%20manager",
}
for k,u in urls.items():
    try:
        r=requests.get(u,headers=H,timeout=25,allow_redirects=True)
        t=r.text
        wall=bool(re.search(r"authwall|login\?|Sign in|join now",t[:6000],re.I)) or "authwall" in r.url
        print("R45",k,r.status_code,len(t),"final",r.url[:80],"authwall",wall,"post_links",len(set(re.findall(r'linkedin\.com/posts/[^"\s<?]+',t))))
    except Exception as e:
        print("R45",k,"ERR",str(e)[:100])
