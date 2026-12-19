"""Remove LinkedIn-post rows added since a cutoff that you would not apply to: pharma / life sciences, junior (assistant / associate / intern), above level, or asking 5+ years.
Rows are saved to the tab 'removed_bad_posts' first; rows are deleted one by one, bottom first (no whole-sheet rewrite, so a concurrent append is never lost);
queued first emails for the removed rows' addresses are marked skipped. Dry run unless apply=yes."""
import os, re, sys
from datetime import datetime, timezone
import tracker
from roles import PHARMA_RE, ABOVE_RE, excluded, too_senior

cut = sys.argv[1] if len(sys.argv) > 1 else "2026-12-19 00:00"
apply = os.getenv("APPLY", "no") == "yes"
ws = tracker.open_sheet(); sp = ws.spreadsheet
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]]
bad = []
for n, r in enumerate(rows[1:], start=2):
    if not re.search(r"linkedin\.com/(posts|feed/update)/", g(r, "post_url")) or g(r, "scraped_at") < cut:
        continue
    text, comp = g(r, "text"), g(r, "company")
    head = text[:300]
    # high-confidence only: a multi-role post's other roles must not remove a role you do want (years are read from the row's own header/opening, not the whole post)
    why = ("pharma" if PHARMA_RE.search(f"{text[:1500]} {comp}") else "junior/excluded" if excluded(text.split("\n")[0][:200]) else "above level" if ABOVE_RE.search(head[:160])
           else "asks 5+ years" if too_senior(text[:300]) else "")
    if why:
        bad.append((n, r, why))
print(f"CLEAN {len(bad)} of the LinkedIn-post rows since {cut} are not apply-worthy")
for n, r, why in bad:
    print("CLEAN", n, why, "|", re.sub(r"\s+", " ", g(r, "text"))[:70], "|", g(r, "company")[:18], "|", (g(r, "emails") or "")[:30], "|", g(r, "status")[:20])
if not apply or not bad:
    sys.exit(0)
try:
    t = sp.worksheet("removed_bad_posts")
except Exception:
    t = sp.add_worksheet("removed_bad_posts", 500, len(h) + 1); t.update(range_name="A1", values=[h + ["why_removed"]])
t.append_rows([r + [""] * (len(h) - len(r)) + [why] for _, r, why in bad], value_input_option="RAW")
emails = {e.strip().lower() for _, r, _ in bad for e in g(r, "emails").split(",") if e.strip()}
for n, _, _ in sorted(bad, key=lambda x: -x[0]):                    # bottom first so row numbers above stay valid
    ws.delete_rows(n)
print("CLEAN deleted", len(bad), "rows")
try:
    log = sp.worksheet("sent_log"); v = log.get_all_values(); st = v[0].index("status")
    upd = [{"range": f"B{i}", "values": [["skipped (not apply-worthy)"]]} for i, r in enumerate(v[1:], start=2) if r and r[0].lower() in emails and r[st] == "queued"]
    if upd: log.batch_update(upd, value_input_option="RAW")
    print("CLEAN queued emails cancelled:", len(upd))
except Exception as e:
    print("CLEAN sent_log:", str(e)[:100])
