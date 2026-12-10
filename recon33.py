import requests, re
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36","Accept-Language":"en"}
U={"dice":"https://www.dice.com/jobs?q=product%20manager","englishjobs":"https://englishjobs.de/jobs?q=product+manager","eluta":"https://www.eluta.ca/search?q=product+manager",
"jobsie":"https://www.jobs.ie/jobs/product-manager","recruitireland":"https://www.recruitireland.com/jobs?keywords=product+manager","tecnoempleo":"https://www.tecnoempleo.com/ofertas-trabajo/?te=product+manager",
"nationalevacaturebank":"https://www.nationalevacaturebank.nl/vacature/zoeken?query=product+manager","iamexpat":"https://www.iamexpat.nl/career/jobs-netherlands?search=product+manager",
"netempregos":"https://www.net-empregos.com/pesquisa-empregos.asp?chaves=product+manager","careerone":"https://www.careerone.com.au/jobs?q=product+manager","hellowork":"https://www.hellowork.com/fr-fr/emploi/recherche.html?k=product+manager",
"naukrigulf":"https://www.naukrigulf.com/product-manager-jobs","justjoin":"https://justjoin.it/job-offers/all-locations/product-management","thehub":"https://thehub.io/jobs?search=product+manager",
"xing":"https://www.xing.com/jobs/search?keywords=product+manager","welcometothejungle":"https://www.welcometothejungle.com/en/jobs?query=product%20manager","jobstreet-sg":"https://sg.jobstreet.com/product-manager-jobs",
"seek":"https://www.seek.com.au/product-manager-jobs","apec":"https://www.apec.fr/candidat/recherche-emploi.html/emploi?motsCles=product%20manager","infojobs":"https://www.infojobs.net/jobsearch/search-results/list.xhtml?keyword=product+manager",
"pracuj":"https://www.pracuj.pl/praca/product%20manager;kw","nodeflair":"https://www.nodeflair.com/jobs?query=product+manager","jobbank":"https://www.jobbank.gc.ca/jobsearch/jobsearch?searchstring=product+manager","landingjobs":"https://landing.jobs/jobs?q=product+manager"}
for k,u in U.items():
    try:
        r=requests.get(u,headers=UA,timeout=25); t=r.text
        print("PT",k,r.status_code,len(t),"pm-mentions",len(re.findall(r"product (manager|owner)",t,re.I)),"captcha" if re.search(r"captcha|cf-chl|Just a moment|Access Denied|px-captcha",t[:6000],re.I) else "",flush=True)
    except Exception as e: print("PT",k,"err",type(e).__name__,flush=True)
