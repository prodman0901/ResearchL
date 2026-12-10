import portals as P
o=P.local_boards(["product manager"])
from collections import Counter
print("LIVE local",len(o),dict(Counter(j["source"] for j in o)),flush=True)
for j in o[:10]: print("LIVE",j["source"],j["title"],j["url"][:70],flush=True)
