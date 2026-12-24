"""Read-only: why queued dev leads are (not) being sent. Counts only, no message text."""
import collections, mailer, dev_email, suppression, tracker
sp = tracker.open_sheet().spreadsheet
ws = sp.worksheet("dev_leads"); vals = ws.get_all_values(); h = vals[0]
rows = [dict(zip(h, v + [""] * len(h))) for v in vals[1:]]
sup = suppression.load(sp)
q = [r for r in rows if r["status"] == "queued"]
c = collections.Counter()
for r in q:
    if not r["email"]: c["queued but no email"] += 1; continue
    if r["email"].lower() in sup: c["suppressed"] += 1; continue
    if mailer.blocked_company(r["email"], r["company"], r["name"], r["signal"]): c["blocked company"] += 1; continue
    if not dev_email.fit(r): c["not fit"] += 1; c["not fit: " + r["pitch"]] += 1; continue
    c["READY"] += 1; c["ready: " + r["pitch"]] += 1
print("DEVFIT total rows", len(rows), "| queued", len(q)); print("DEVFIT by status:", dict(collections.Counter(r["status"] for r in rows).most_common(10)))
for k, v in sorted(c.items()): print("DEVFIT", k, v)
