import bigco, ats
from collections import Counter
o=bigco.oracle_hcm()
print("LIVE oracle",len(o),dict(Counter(j["company"] for j in o)),flush=True)
for j in o[:8]: print("LIVE",j["company"],j["title"],j["location"],flush=True)
w=ats.workday(); print("LIVE workday",len(w),dict(Counter(j["company"] for j in w)),flush=True)
o=[j for s in ("razorpaysoftwareprivatelimited","groww","freshworks","openfinancial") for j in ats.one(s)]
print("LIVE slugs",len(o),dict(Counter(j["company"] for j in o)),flush=True)
