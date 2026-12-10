import ats
j=ats.workday()
from collections import Counter
print("LIVE workday",len(j),dict(Counter(x["company"] for x in j)),flush=True)
o=ats.collect()
print("LIVE ats total",len(o),flush=True)
c=Counter(x["company"] for x in o)
for k,v in c.most_common(60): print("LIVE",k,v,flush=True)
