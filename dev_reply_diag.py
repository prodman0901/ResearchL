"""Read-only: how many dev first emails got a reply, by pitch and by source (counts only, no text)."""
import collections
import tracker
v = tracker.open_sheet().spreadsheet.worksheet("dev_leads").get_all_values(); h = v[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
sent = [r for r in v[1:] if g(r, "first_sent")]
print("DEVREPLY statuses among sent:", dict(collections.Counter(re.sub(r"\d+", "N", g(r, "status"))[:22] for r in sent).most_common(10)) if (re := __import__("re")) else "")
rep = lambda r: g(r, "status").startswith(("replied", "interested", "meeting")) or "repl" in g(r, "status").lower()
print(f"DEVREPLY first emails sent all time {len(sent)} | replied {sum(1 for r in sent if rep(r))}")
for col in ("pitch", "source"):
    c = collections.Counter(); r2 = collections.Counter()
    for r in sent:
        k = g(r, col)[:22]; c[k] += 1; r2[k] += rep(r)
    print(f"DEVREPLY by {col}:", {k: f"{r2[k]}/{n}" for k, n in c.most_common(10)})
