"""Remove still-open rows from Sheet1 whose post_url contains a text (argv[1]); APPLY=yes deletes, otherwise a preview. Saved copies go to tab removed_rows."""
import os, sys, tracker
sub = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
assert len(sub) >= 7, "give a distinctive part of the link or the author"
ws = tracker.open_sheet(); rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
hit = [(n, r) for n, r in enumerate(rows[1:], start=2) if (sub.lower() in (r + [""] * len(h))[ix["post_url"]].lower() or sub.lower() in (r + [""] * len(h))[ix["author"]].lower()) and (r + [""] * len(h))[ix["status"]].lower().startswith(("to do", "queued", ""))]
print(f"REMOVE {len(hit)} rows contain {sub!r}")
for n, r in hit: print("REMOVE row", n, "|", (r + [""] * len(h))[ix["post_url"]][:100], "|", (r + [""] * len(h))[ix["status"]][:30])
if os.getenv("APPLY") == "yes" and hit:
    sp = ws.spreadsheet
    try: bk = sp.worksheet("removed_rows")
    except Exception: bk = sp.add_worksheet("removed_rows", 1000, len(h))
    bk.append_rows([r for _, r in hit], insert_data_option="INSERT_ROWS")
    for n, _ in sorted(hit, reverse=True): ws.delete_rows(n)
    print("REMOVE deleted", len(hit))

if os.getenv("APPLY") == "yes" and hit:                                  # a queued first email for a removed row must not go out
    try:
        lg = ws.spreadsheet.worksheet("sent_log"); lv = lg.get_all_values(); lh = lv[0]
        pc, sc = lh.index("post_url"), lh.index("status")
        urls = {(r + [""] * len(h))[ix["post_url"]] for _, r in hit}
        cancel = [i for i, r in enumerate(lv[1:], start=2) if (r + [""] * 30)[pc] in urls and (r + [""] * 30)[sc] == "queued"]
        from gspread.utils import rowcol_to_a1
        lg.batch_update([{"range": rowcol_to_a1(i, sc + 1), "values": [["cancelled"]]} for i in cancel])
        print("REMOVE cancelled queued emails:", len(cancel))
    except Exception as e:
        print("REMOVE could not cancel queued emails:", type(e).__name__, str(e)[:100])
