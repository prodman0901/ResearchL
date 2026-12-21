"""Read-only: sample dev_leads signals/text per source so emails can be matched to the real requirement."""
import collections, tracker
ws = tracker.open_sheet().spreadsheet.worksheet("dev_leads")
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
print("DEVSIG columns:", h)
seen = collections.Counter()
for r in rows[1:]:
    if "@" not in g(r, "email"): continue
    s = g(r, "source")
    if seen[s] >= 3: continue
    seen[s] += 1
    print("DEVSIG |", s, "|", g(r, "company"), "|", g(r, "pitch"), "|", g(r, "country"), "|", " ".join(g(r, "signal").split())[:260])
