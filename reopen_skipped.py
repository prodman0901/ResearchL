"""post_inbox rows that were skipped only because a detail was missing (no named city, no hiring words, or the old 5+ years rule) are reset so the inbox re-reads them under the lenient rule. APPLY=yes resets; otherwise a count."""
import os, re, collections, gspread, json
from google.oauth2.service_account import Credentials
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]), scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
ws = sp.worksheet("post_inbox"); rows = ws.get_all_values()
MISSING = re.compile(r"no named indian place|not hiring|asks 5\+ years", re.I)
hit = [i for i, r in enumerate(rows[1:], start=2) if (r + [""] * 7)[2] == "skipped" and MISSING.search((r + [""] * 7)[3])]
print("REOPEN skipped rows by reason:", dict(collections.Counter((rows[i - 1] + [""] * 7)[3] for i in range(2, len(rows) + 1) if (rows[i - 1] + [""] * 7)[2] == "skipped")))
print("REOPEN to re-read:", len(hit))
if os.getenv("APPLY") == "yes" and hit:
    ws.batch_update([{"range": f"C{i}:D{i}", "values": [["", ""]]} for i in hit], value_input_option="RAW"); print("REOPEN reset", len(hit))
