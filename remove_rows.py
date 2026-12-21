"""Remove still-open rows from Sheet1 whose post_url contains a text (argv[1]); APPLY=yes deletes, otherwise a preview. Saved copies go to tab removed_rows."""
import os, sys, tracker
sub = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
assert len(sub) >= 12, "give a distinctive part of the link"
ws = tracker.open_sheet(); rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
hit = [(n, r) for n, r in enumerate(rows[1:], start=2) if sub in (r + [""] * len(h))[ix["post_url"]] and (r + [""] * len(h))[ix["status"]].lower().startswith(("to do", "queued", ""))]
print(f"REMOVE {len(hit)} rows contain {sub!r}")
for n, r in hit: print("REMOVE row", n, "|", (r + [""] * len(h))[ix["post_url"]][:100], "|", (r + [""] * len(h))[ix["status"]][:30])
if os.getenv("APPLY") == "yes" and hit:
    sp = ws.spreadsheet
    try: bk = sp.worksheet("removed_rows")
    except Exception: bk = sp.add_worksheet("removed_rows", 1000, len(h))
    bk.append_rows([r for _, r in hit], insert_data_option="INSERT_ROWS")
    for n, _ in sorted(hit, reverse=True): ws.delete_rows(n)
    print("REMOVE deleted", len(hit))
