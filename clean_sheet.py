"""Tidy sheet1 into ONE clean table: a single header row (tracker.HEADER order), every row aligned to it, junk '0' city/country
blanked, sorted best-fit first, frozen header + filter + readable widths. Dry run by default; `apply` backs up then writes.
Row layout detection: new order has a date in the scraped_at column, the old (LEGACY) order has it in column A."""
import json, os, re, sys, collections
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials
import tracker

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
H, L = tracker.HEADER, tracker.LEGACY


def classify(r):
    r = r + [""] * (len(H) - len(r))
    if r[:len(H)] == H or r[:len(L)] == L:
        return "header"
    if DATE.match(r[H.index("scraped_at")]) and not DATE.match(r[0]):
        return "new"
    if DATE.match(r[L.index("scraped_at")]):
        return "old"
    return "unknown"


def tidy(rows):
    out, kinds = [], collections.Counter()
    for r in rows:
        k = classify(r); kinds[k] += 1
        if k == "header":
            continue
        if k == "old":
            r = tracker.reorder([r], H)[0]
        r = (r + [""] * len(H))[:len(H)]
        for c in ("city", "country"):
            if r[H.index(c)].strip() == "0":
                r[H.index(c)] = ""
        out.append((k, r))
    def fit(kr):
        try: return float(kr[1][H.index("fit_score")])
        except ValueError: return -1
    out.sort(key=lambda kr: kr[1][H.index("scraped_at")], reverse=True)    # newest first ...
    out.sort(key=lambda kr: -fit(kr))                                     # ... then best fit first (stable)
    return [r for k, r in out if k != "unknown"] + [r for k, r in out if k == "unknown"], kinds


def main():
    apply = len(sys.argv) > 1 and sys.argv[1] == "apply"
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    ws = sp.sheet1
    rows = ws.get_all_values()
    data, kinds = tidy(rows)
    print("input rows:", len(rows), "layouts:", dict(kinds), "-> output data rows:", len(data))
    pu = H.index("post_url")
    before = collections.Counter(r[L.index("post_url")] if classify(r) == "old" else r[pu] for r in (x + [""] * 27 for x in rows) if classify(r) in ("old", "new"))
    after = collections.Counter(r[pu] for r in data)
    print("post_url preserved:", before == after)
    unk = [r[:6] for r in rows if classify(r) == "unknown"][:5]
    print("unknown sample:", unk)
    if not apply:
        return
    assert before == after, "refusing: data would change"
    ws.duplicate(new_sheet_name="backup_before_clean_" + datetime.now(timezone.utc).strftime("%m%d_%H%M"))
    n = len(data) + 1
    if ws.row_count < n: ws.add_rows(n - ws.row_count)
    ws.update(range_name="A1", values=[H] + data, value_input_option="RAW")
    if ws.row_count > n + 200:
        ws.resize(rows=n + 200)
    else:
        ws.batch_clear([f"A{n + 1}:AA{ws.row_count}"])
    sid = ws.id
    widths = {"role_type": 130, "source": 110, "company": 160, "reach_via": 100, "apply_links": 220, "resume_link": 220, "post_url": 220,
              "author_url": 140, "text": 320}
    reqs = [{"updateSheetProperties": {"properties": {"sheetId": sid, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 3}},
                                       "fields": "gridProperties(frozenRowCount,frozenColumnCount)"}},
            {"setBasicFilter": {"filter": {"range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": n, "startColumnIndex": 0, "endColumnIndex": len(H)}}}},
            {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1},
                            "cell": {"userEnteredFormat": {"textFormat": {"bold": True}, "backgroundColor": {"red": .9, "green": .93, "blue": 1}}},
                            "fields": "userEnteredFormat(textFormat,backgroundColor)"}},
            {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 1, "endRowIndex": n},
                            "cell": {"userEnteredFormat": {"wrapStrategy": "CLIP", "verticalAlignment": "TOP"}},
                            "fields": "userEnteredFormat(wrapStrategy,verticalAlignment)"}}]
    for i, c in enumerate(H):
        reqs.append({"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                                                   "properties": {"pixelSize": widths.get(c, 95)}, "fields": "pixelSize"}})
    sp.batch_update({"requests": reqs})
    print("written:", n, "rows incl. header")


if __name__ == "__main__":
    main()
