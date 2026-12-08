"""Hourly sender: sends a few queued applications and due follow-ups (see mailer.send_due), then refreshes the
status column on the main sheet. Run by .github/workflows/send.yml."""
import json, os

import gspread
from google.oauth2.service_account import Credentials

import mailer


def main():
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sh = gspread.authorize(creds).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    rows = mailer.send_due(sh)
    ws = sh.sheet1
    head = ws.row_values(1)
    if "post_url" not in head or "status" not in head:
        return
    pu, st = head.index("post_url"), head.index("status")
    by_url = {r["post_url"]: mailer.status_text(r) for r in rows if r.get("post_url")}
    urls, cur = ws.col_values(pu + 1), ws.col_values(st + 1)
    cur += [""] * (len(urls) - len(cur))
    from gspread.utils import rowcol_to_a1
    data = [{"range": rowcol_to_a1(i + 1, st + 1), "values": [[by_url[u]]]}
            for i, u in enumerate(urls) if i and u in by_url and cur[i] != by_url[u]]
    if data:
        ws.batch_update(data, value_input_option="RAW")
    print(f"Status updated on {len(data)} rows")


if __name__ == "__main__":
    main()
