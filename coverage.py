"""Checks every company in company_pages.txt: opens its career page, detects which hiring platform it uses and whether we can read it."""
import re, requests
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36","Accept-Language":"en"}
FP=[("workday",r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)"),
 ("greenhouse",r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([a-z0-9_-]+)"),("lever",r"jobs\.lever\.co/([a-z0-9_-]+)"),
 ("ashby",r"jobs\.ashbyhq\.com/([a-z0-9_.-]+)"),("smartrecruiters",r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)"),
 ("workable",r"apply\.workable\.com/([a-z0-9_-]+)"),("recruitee",r"([a-z0-9-]+)\.recruitee\.com"),("keka",r"([a-z0-9-]+)\.keka\.com"),
 ("freshteam",r"([a-z0-9-]+)\.freshteam\.com"),("eightfold",r"([a-z0-9-]+)\.eightfold\.ai"),("oracle_hcm",r"([a-z0-9.-]+\.oraclecloud\.com)/hcmUI"),
 ("icims",r"([a-z0-9-]+)\.icims\.com"),("successfactors",r"(career\d*\.successfactors\.(?:com|eu)|[a-z0-9-]+\.sapsf\.com)"),("taleo",r"([a-z0-9-]+)\.taleo\.net"),
 ("phenom",r"phenompeople|cdn\.phenompeople|ph-cdn"),("avature",r"([a-z0-9-]+)\.avature\.net"),("brassring",r"brassring\.com"),
 ("turbohire",r"turbohire\.co"),("darwinbox",r"([a-z0-9-]+)\.darwinbox\.in"),("zoho_recruit",r"zohorecruit\.(?:com|in)|recruit\.zoho"),
 ("radancy",r"tmpwebeng|talentbrew|radancy"),("jobvite",r"jobs\.jobvite\.com/([a-z0-9_-]+)"),("breezy",r"([a-z0-9-]+)\.breezy\.hr"),
 ("pinpoint",r"([a-z0-9-]+)\.pinpointhq\.com"),("teamtailor",r"([a-z0-9-]+)\.teamtailor\.com"),("cutshort",r"cutshort\.io/company"),("naukri",r"naukri\.com/[a-z0-9-]*-jobs-careers")]
READABLE={"workday","greenhouse","lever","ashby","smartrecruiters","workable","recruitee","keka","freshteam","eightfold"}
def detect(text,url=""):
    hay=text+" "+url; hits=[]
    for name,rx in FP:
        m=re.search(rx,hay)
        if m: hits.append((name,m.group(0)[:110]))
    return hits
def probe(line):
    name,url=line.strip().split("|",1)
    st,hits,final="",[],url
    cands=[url]; p=urlparse(url)
    if p.path not in ("","/"): cands.append(f"{p.scheme}://{p.netloc}/")
    cands += [f"{p.scheme}://{p.netloc}/careers",f"{p.scheme}://{p.netloc}/jobs"]
    for u in cands:
        try:
            r=requests.get(u,headers=UA,timeout=20,allow_redirects=True); final=r.url
            if r.status_code==200:
                hits=detect(r.text,r.url)
                st="ok"
                if hits: break
            elif not st: st=f"http {r.status_code}"
        except Exception as e:
            if not st: st="error "+type(e).__name__
    return name,url,st,hits,final
def main():
    lines=[l for l in open("company_pages.txt") if "|" in l]
    with ThreadPoolExecutor(12) as ex: res=list(ex.map(probe,lines))
    summary={}
    for name,url,st,hits,final in res:
        plat=hits[0][0] if hits else "-"
        read="READABLE" if plat in READABLE else ("hr-platform" if hits else "unknown")
        summary[read]=summary.get(read,0)+1
        print(f"COV {name} | {st} | {plat} | {read} | {hits[0][1] if hits else final[:70]}",flush=True)
    print("COVSUM",summary,flush=True)
main()
