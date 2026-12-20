"""Read-only: dev emails sent since a cutoff (UTC 'YYYY-MM-DD HH:MM'): recipient, sender, subject, body."""
import sys, tracker
cut = sys.argv[1] if len(sys.argv) > 1 else "2026-12-20 11:00"
ws = tracker.open_sheet().spreadsheet.worksheet("dev_leads")
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
out = [r for r in rows[1:] if g(r, "first_sent") >= cut and g(r, "status") not in ("queued",)]
print(f"DEVSENT {len(out)} sent since {cut} UTC")
for n, r in enumerate(out, 1):
    print(f"DEVSENT ===== {n} | to {g(r,'email')} | from {g(r,'sender')} | {g(r,'source')} | {g(r,'country')} | {g(r,'status')}")
    print("DEVSENT Subject:", g(r, "subject"))
    for ln in g(r, "body").split("\n"): print("DEVSENT |", ln)
