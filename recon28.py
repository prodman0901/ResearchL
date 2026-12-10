import re, requests, json
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"}
t=requests.get("https://flexiple.com/gcc/india",headers=UA,timeout=30).text
# find inline data array with objects having n: (name)
names=re.findall(r"\{[^{}]*?\bn:\s*['\"]([^'\"]{2,60})['\"][^{}]*?\}",t)
print("LIVE flex names",len(names),flush=True)
print("FLEXN "+" ;; ".join(dict.fromkeys(names)),flush=True)
import portals as P
o=P.turbohire_browser(); print("LIVE turbo",len(o),[ (j["title"],j["location"]) for j in o[:8]],flush=True)
# flipkart turbohire url
r=requests.get("https://www.flipkartcareers.com/",headers=UA,timeout=30); print("LIVE flipkart turbohire", re.findall(r"https?://[a-z0-9.-]*turbohire\.co[^\"' <]*",r.text)[:3],flush=True)
