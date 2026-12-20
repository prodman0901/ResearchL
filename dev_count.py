"""Read-only: dev_leads totals, how many have an email, by status."""
import collections, tracker
ws = tracker.open_sheet().spreadsheet.worksheet("dev_leads")
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
em = [r for r in rows[1:] if "@" in g(r, "email")]
print("DEVCOUNT total leads:", len(rows) - 1, "| with email:", len(em), "| unique emails:", len({g(r, "email").lower() for r in em}))
print("DEVCOUNT by status (with email):", dict(collections.Counter(g(r, "status") for r in em)))
print("DEVCOUNT by source (with email):", dict(collections.Counter(g(r, "source") for r in em).most_common(10)))
