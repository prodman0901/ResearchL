"""Hide tabs that are not relevant / actionable (hiding is reversible: right-click 'Show sheet'). APPLY=yes hides, otherwise a list only."""
import os, tracker
sp = tracker.open_sheet().spreadsheet
print("TABS spreadsheet id:", sp.id)
SHOW = ("Sheet1", "final_product_roles", "posts_today", "dev_leads_today", "dev_leads", "sent_log")     # what you act on: roles, today's posts, dev leads, mail status
ws_all = sp.worksheets()
for w in ws_all:
    keep = w.title in SHOW
    print(f"TABS {'SHOW' if keep else 'hide'} | {w.title} | {w.row_count}x{w.col_count} | hidden now: {w.isSheetHidden}")
if os.getenv("APPLY") == "yes":
    reqs = [{"updateSheetProperties": {"properties": {"sheetId": w.id, "hidden": w.title not in SHOW}, "fields": "hidden"}} for w in ws_all]
    sp.batch_update({"requests": reqs}); print("TABS applied: hidden", sum(1 for w in ws_all if w.title not in SHOW), "tabs")
