"""Counts only (this repo's logs are public): replies in reply_drafts by class, kind and status, and company + class for the latest ones. No message text, subjects or addresses."""
import collections, tracker
sp = tracker.open_sheet().spreadsheet
v = sp.worksheet("reply_drafts").get_all_values(); h = v[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]].strip() if c in ix else ""
rows = v[1:]
print("RSTAT replies in the tab:", len(rows), "| first", min((g(r, "received_at") for r in rows), default=""), "| last", max((g(r, "received_at") for r in rows), default=""))
print("RSTAT by class:", dict(collections.Counter(g(r, "class") for r in rows)))
print("RSTAT by kind:", dict(collections.Counter(g(r, "kind") or "?" for r in rows)))
print("RSTAT by status:", dict(collections.Counter(re.sub(r"\(.*", "", g(r, "status")).strip() for r in rows)) if (re := __import__("re")) else 0)
print("RSTAT summaries:", dict(collections.Counter(g(r, "summary")[:40] for r in rows).most_common(12)))
for r in sorted(rows, key=lambda r: g(r, "received_at"))[-25:]:
    print("RSTAT |", g(r, "received_at")[:16], "|", g(r, "kind") or "?", "|", (g(r, "company") or "-")[:28], "|", g(r, "class"), "|", g(r, "summary")[:60], "|", g(r, "status")[:28])
