import re, requests
from urllib.parse import urljoin
H={"User-Agent":"Mozilla/5.0 (compatible; tender-research)"}
base="https://www.finance.gov.lc/tenders"
h=requests.get(base,headers=H,timeout=30).text
ls=re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>',h,re.S|re.I)
cl=lambda t: re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",t)).strip()
print("R41 nonview links:",[(urljoin(base,u),cl(t)[:40]) for u,t in ls if "/view/" not in u and re.search("tender|notice|procure|proposal|categor|page",u+t,re.I)][:40])
for pat in ("/tenders/index/2","/tenders/category/","/tenders?page=2","/tenders/index/"):
    pass
cats=[urljoin(base,u) for u,t in ls if re.search(r"/tenders/(index|category|list|page)",u)]
print("R41 cats",cats[:15])
for u in cats[:6]:
    x=requests.get(u,headers=H,timeout=30).text
    v=re.findall(r'href="([^"]*tenders/view/\d+)"',x)
    print("R41",u,len(v),v[:5],"880" in " ".join(v))
