import collections, tracker, devleads
sh = tracker.open_sheet().spreadsheet
ws = sh.worksheet("dev_leads")
rows = ws.get_all_records()
print("R42 total", len(rows))
print("R42 with email", sum(1 for r in rows if str(r.get("email","")).strip()))
by = collections.Counter(); byem = collections.Counter(); st = collections.Counter()
for r in rows:
    s = str(r.get("source","")).split(" ")[0:2]; k = " ".join(s)
    by[k] += 1
    if str(r.get("email","")).strip(): byem[k] += 1
    st[r.get("status","")] += 1
print("R42 status", dict(st))
for k, v in by.most_common(40): print("R42 src", k, v, "email", byem[k])
