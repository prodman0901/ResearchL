import portals as P
from collections import Counter
o=P.free_job_apis(["product manager"])
print("LIVE free apis",len(o),dict(Counter(j["source"] for j in o)),flush=True)
for j in o[:15]: print("LIVE",j["source"],"|",j["title"],"|",j["company"],"|",j["location"][:30],flush=True)
