import re, requests, html
r=requests.get("https://www.finance.gov.lc/tenders/view/880",headers={"User-Agent":"Mozilla/5.0 (compatible; tender-research)"},timeout=40)
t=html.unescape(re.sub(r"\s+"," ",re.sub(r"<(script|style)[^>]*>.*?</\1>"," ",r.text,flags=re.S)))
t=re.sub(r"<[^>]+>"," ",t); t=re.sub(r"\s+"," ",t)
print("R38 status",r.status_code,len(r.text))
print("R38 emails",set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",r.text)))
print("R38 links",[m for m in re.findall(r'href="([^"]+\.(?:pdf|docx?))"',r.text)][:10])
print("R38 TEXT",t[:2500])
