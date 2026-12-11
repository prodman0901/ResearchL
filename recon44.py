import requests, re, html
H={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
q='site:linkedin.com/posts "we are hiring" "product manager"'
tests={
 "ddg_html":("https://html.duckduckgo.com/html/",{"q":q}),
 "ddg_lite":("https://lite.duckduckgo.com/lite/",{"q":q}),
 "bing":("https://www.bing.com/search",{"q":q,"count":50}),
 "brave":("https://search.brave.com/search",{"q":q}),
 "mojeek":("https://www.mojeek.com/search",{"q":q}),
 "startpage":("https://www.startpage.com/do/search",{"query":q}),
}
for k,(u,p) in tests.items():
    try:
        r=requests.get(u,params=p,headers=H,timeout=25)
        links=re.findall(r'linkedin\.com/(?:posts|feed/update)/[^"&\s<]+',html.unescape(r.text))
        cap=bool(re.search(r"captcha|unusual traffic|verify you are|robot",r.text,re.I))
        print("R44",k,r.status_code,len(r.text),"li_links",len(set(links)),"captcha",cap)
    except Exception as e:
        print("R44",k,"ERR",str(e)[:100])
