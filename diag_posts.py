import re, sys
import tracker
ws = tracker.open_sheet(); rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]]
print("DIAG rows", len(rows) - 1, "| header", h[:6])
for pat in ["himandri", "sanchi-jaiswal", "mahith-kota", "snigdha-das", "pooja-singh", "nidhi-chandel", "rojalini", "devvarat", "harsh1202", "silky-chitra", "manisha-kannojia", "mohammedismailk"]:
    hit = [i for i, r in enumerate(rows[1:], start=2) if pat in " ".join(r).lower()]
    print("DIAG", pat, "rows anywhere:", len(hit), hit[:4], [g(rows[i - 1], "post_url")[-40:] for i in hit[:2]])
sc = sorted(g(r, "scraped_at") for r in rows[1:] if g(r, "scraped_at"))
print("DIAG scraped_at max", sc[-3:], "count>=2026-12-19:", sum(1 for s in sc if s >= "2026-12-19"))

print("DIAG last 6 row numbers' post_url:", [(len(rows) - k, g(rows[-k], "post_url")[-50:], g(rows[-k], "scraped_at")) for k in range(1, 7)])
import collections
print("DIAG scraped_at day histogram (last 4 days):", sorted(collections.Counter(s[:10] for s in sc if s >= "2026-12-16").items()))
