import ats, collections
sl = ats.slugs(); print("LIVE slugs", len(sl), flush=True)
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(12) as ex: res = list(ex.map(ats.one, sl))
hit = [(s, len(r)) for s, r in zip(sl, res) if r]
print("LIVE companies with matching roles", len(hit), "of", len(sl), flush=True)
print("LIVE top", sorted(hit, key=lambda x: -x[1])[:40], flush=True)
c = collections.Counter(j["source"] for r in res for j in r); print("LIVE by ats", dict(c), flush=True)
import bigco
for fn in (bigco.amazon, bigco.eightfold):
    try: o = fn(); print("LIVE", fn.__name__, len(o), [(j["title"], j["company"]) for j in o[:3]], flush=True)
    except Exception as e: print("LIVE", fn.__name__, "ERR", e, flush=True)
w = ats.workday(); print("LIVE workday total", len(w), flush=True)
