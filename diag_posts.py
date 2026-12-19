import re, sys
import tracker
ws = tracker.open_sheet(); rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]]
print("DIAG rows", len(rows) - 1, "| header", h[:6])
for pat in ["himandri", "sanchi-jaiswal", "mahith-kota", "snigdha-das", "pooja-singh", "nidhi-chandel", "rojalini", "devvarat", "harsh1202", "silky-chitra", "manisha-kannojia", "mohammedismailk"]:
    hit = [r for r in rows[1:] if pat in g(r, "post_url")]
    print("DIAG", pat, len(hit), [g(r, "scraped_at") for r in hit][:3])
sc = sorted(g(r, "scraped_at") for r in rows[1:] if g(r, "scraped_at"))
print("DIAG scraped_at max", sc[-3:], "count>=2026-12-19:", sum(1 for s in sc if s >= "2026-12-19"))
