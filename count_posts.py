import collections, re, sys
import tracker
cut = sys.argv[1] if len(sys.argv) > 1 else "2026-12-18 18:30"
ws = tracker.open_sheet(); rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]]
seen, by, reach = {}, collections.Counter(), collections.Counter()
for r in rows[1:]:
    u = re.sub(r"#job\d+$", "", g(r, "post_url"))
    if not re.search(r"linkedin\.com/(posts|feed/update)/", u) or g(r, "scraped_at") < cut: continue
    k = g(r, "keyword")
    grp = "pasted/leads by you" if k in ("shared-post", "verified-lead") else "found automatically"
    if u in seen: continue
    seen[u] = grp; by[grp] += 1; reach[(grp, g(r, "reach_via"))] += 1
print("COUNT unique LinkedIn posts since", cut, "UTC:", dict(by))
for k, v in sorted(reach.items()): print("COUNT  ", k, v)
