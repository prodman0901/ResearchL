import os
os.environ["CAREER_PAGES_BUDGET_SECS"]="600"
import portals
j=portals.career_pages_browser()
print("RECON36 total",len(j))
from collections import Counter
for c,n in Counter(x["company"] for x in j).most_common(25): print("RECON36",c,n)
for x in j[:15]: print("RECON36",x["company"],"|",x["title"],"|",x["url"][:90])
