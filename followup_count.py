"""Read-only: how many existing threads are, or will become, due for follow-up #6 (day 60) and #7 (day 90). Counts only: nothing is written and
no address or text is printed (this repo is public, so Actions logs are world-readable).      python followup_count.py"""
import json, os
from datetime import datetime, timezone

import gspread
from google.oauth2.service_account import Credentials

import mailer


def rows_of(ws):
    vals = ws.get_all_values()
    if not vals:
        return []
    head = vals[0]
    return [dict(zip(head, v + [""] * len(head))) for v in vals[1:] if v and v[0]]


def report(name, rows, addr_col):
    now = datetime.now(timezone.utc)
    on_route = [r for r in rows if r.get("status") in ({"sent"} | {f"followup{i} sent" for i in range(1, 7)}) and r.get("first_sent")]
    ages = [mailer.days_since(r["first_sent"], now) for r in on_route]
    by = {}
    for r in on_route:
        by[r["status"]] = by.get(r["status"], 0) + 1
    f5 = [r for r in on_route if r["status"] == "followup5 sent"]
    due6 = [r for r in on_route if (mailer.next_followup(r, now) or ("", 0))[1] == 6]
    due7 = [r for r in on_route if (mailer.next_followup(r, now) or ("", 0))[1] == 7]
    soon = lambda lo, hi: sum(1 for a, r in zip(ages, on_route) if r["status"] != "followup7 sent" and lo <= 60 - a <= hi and a >= 0)
    print(f"[{name}] threads: {len(rows)}; on the no-reply route: {len(on_route)} {dict(sorted(by.items()))}")
    print(f"[{name}] oldest thread on the route: {max(ages) if ages else 0} days; finished the old route (follow-up 5 sent): {len(f5)}")
    print(f"[{name}] due for #6 right now: {len(due6)}; due for #7 right now: {len(due7)}")
    print(f"[{name}] will reach day 60 (#6) within the next 7 days: {soon(1, 7)}, 8-30 days: {soon(8, 30)}, 31-60 days: {soon(31, 60)}")
    soft = sum(1 for r in rows if r.get("status") == "no_roles_now"); opt = sum(1 for r in rows if r.get("status") in ("opted_out", "suppressed"))
    print(f"[{name}] never on this route (polite-no check-in lane: {soft}; opted out / suppressed: {opt})")


if __name__ == "__main__":
    creds = Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]), scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sp = gspread.authorize(creds).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    report("jobs", rows_of(sp.worksheet(mailer.LOG_TAB)), "to")
    try:
        report("dev leads", rows_of(sp.worksheet("dev_leads")), "email")
    except Exception as e:
        print(f"[dev leads] not readable ({type(e).__name__})")
