import portals as P
from collections import Counter
o=P.local_boards(["product manager","product owner"])
print("LIVE local",len(o),dict(Counter(j["source"] for j in o)),flush=True)
seen=set()
for j in o:
    if j["source"] not in seen or sum(1 for x in o if x["source"]==j["source"])<0: pass
for src in dict.fromkeys(j["source"] for j in o):
    for j in [x for x in o if x["source"]==src][:2]: print("LIVE",src,"|",j["title"][:70],"|",j["url"][:90],flush=True)
