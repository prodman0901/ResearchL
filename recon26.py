import requests,re
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"}
r=requests.get("https://flexiple.com/gcc/india",headers=UA,timeout=30)
print("LIVE status",r.status_code,len(r.text),flush=True)
t=r.text
print("LIVE next",bool(re.search(r"__NEXT_DATA__",t)),flush=True)
names=re.findall(r'href="(/gcc/[^"]+)"[^>]*>([^<]{2,60})<',t)
print("LIVE links",len(names),names[:40],flush=True)
import html
txt=re.sub(r"<script.*?</script>|<style.*?</style>","",t,flags=re.S); txt=html.unescape(re.sub(r"<[^>]+>","\n",txt))
lines=[l.strip() for l in txt.split("\n") if 2<len(l.strip())<60]
print("LIVE text",len(lines),flush=True)
for l in lines[:400]: print("LIVE |",l,flush=True)
