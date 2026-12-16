"""Reorder sheet1's columns to tracker.HEADER in place (moveDimension: keeps data, formats, widths).
Usage: python migrate_columns.py            # dry run: prints the plan only
       python migrate_columns.py apply      # backs sheet1 up to a new tab, then moves columns
Columns not in HEADER stay after the listed ones."""
import json, os, sys
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials
import tracker


def plan(current, target):
    """List of (name, from_index, to_index) moves, in order, that turn current into target (0-based)."""
    cur = list(current); moves = []
    for i, name in enumerate(target):
        j = cur.index(name)
        if j != i:
            moves.append((name, j, i))
            cur.insert(i, cur.pop(j))
    return moves, cur


def main():
    apply = len(sys.argv) > 1 and sys.argv[1] == "apply"
    creds = Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
                                                  scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sp = gspread.authorize(creds).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    ws = sp.sheet1
    cur = [c for c in ws.row_values(1)]
    missing = [h for h in tracker.HEADER if h not in cur]
    if missing:
        sys.exit(f"missing columns in sheet: {missing}")
    target = tracker.HEADER + [c for c in cur if c and c not in tracker.HEADER]
    moves, final = plan(cur, target)
    print(f"{len(moves)} moves; final == target: {final[:len(target)] == target}")
    for m in moves: print("  ", m)
    if not apply or not moves:
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    ws.duplicate(new_sheet_name=f"backup_sheet1_{stamp}")
    print("backup tab created")
    reqs = [{"moveDimension": {"source": {"sheetId": ws.id, "dimension": "COLUMNS", "startIndex": j, "endIndex": j + 1},
                               "destinationIndex": i}} for _, j, i in moves]
    sp.batch_update({"requests": reqs})
    print("header now:", ws.row_values(1)[:len(target)] == target)


if __name__ == "__main__":
    main()
