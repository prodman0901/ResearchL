import re, requests
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"}
t=requests.get("https://flexiple.com/gcc/india",headers=UA,timeout=30).text
for m in list(re.finditer(r"Goldman",t))[:3]:
    print("CTX",t[max(0,m.start()-300):m.end()+300].replace("\n"," "),flush=True)
for m in list(re.finditer(r"const \w+ ?= ?\[",t))[:6]: print("ARR",t[m.start():m.start()+300].replace("\n"," "),flush=True)
