import re, requests, html
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"}
t=requests.get("https://flexiple.com/gcc/india",headers=UA,timeout=30).text
n=[html.unescape(x).strip() for x in re.findall(r'class="gcc-name">([^<]+)<',t)]
n=list(dict.fromkeys(n)); print("LIVE flex",len(n),flush=True)
print("FLEXN "+" ;; ".join(n),flush=True)
