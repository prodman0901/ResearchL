"""Daily dump of every email sent, per sending account (job mailboxes and the Catalit mailbox), for the IST day (default: today; DUMP_DATE=YYYY-MM-DD for another day).
Rows go to tab daily_sent_dump (date, account, kind, stage, to, subject, time IST); counts per account go to Telegram."""
import os
from datetime import datetime, timedelta, timezone
import tracker, mailer
from devleads import HEADER as DEV_H, TAB as DEV_TAB

STAGES = [("first_sent", "first email"), ("followup1_sent", "follow-up 1"), ("followup2_sent", "follow-up 2"), ("followup3_sent", "follow-up 3"),
          ("followup4_sent", "follow-up 4"), ("followup5_sent", "follow-up 5"), ("followup6_sent", "follow-up 6"), ("followup7_sent", "follow-up 7")]
H = ["date_ist", "account", "kind", "stage", "to", "subject", "time_ist"]


def ist(ts):
    t = mailer.parse_ts(ts)
    return t + timedelta(hours=5, minutes=30) if t else None


def main():
    sp = tracker.open_sheet().spreadsheet
    day = os.getenv("DUMP_DATE") or (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")
    main_acct = (os.environ.get("SMTP_USER") or "").lower()
    out = []
    for r in mailer.load_log_rows(sp.worksheet(mailer.LOG_TAB)):
        for col, name in STAGES:
            t = ist(r.get(col, ""))
            if t and t.strftime("%Y-%m-%d") == day:
                out.append([day, (r.get("sender") or main_acct).lower(), "job application", name, r.get("to", ""), (r.get("subject") or "")[:90], t.strftime("%H:%M")])
    try:
        for v in sp.worksheet(DEV_TAB).get_all_values()[1:]:
            r = dict(zip(DEV_H, v + [""] * len(DEV_H)))
            for col, name in STAGES:
                t = ist(r.get(col, ""))
                if t and t.strftime("%Y-%m-%d") == day:
                    out.append([day, (r.get("sender") or "").lower(), "dev lead", name, r.get("email", ""), (r.get("subject") or "")[:90], t.strftime("%H:%M")])
    except Exception as e:
        print("DUMP dev_leads unreadable:", type(e).__name__)
    out.sort(key=lambda x: (x[1], x[6]))
    try:
        ws = sp.worksheet("daily_sent_dump")
    except Exception:
        ws = sp.add_worksheet("daily_sent_dump", 5000, len(H)); ws.update(range_name="A1", values=[H])
    have = {(r[0], r[1], r[3], r[4]) for r in ws.get_all_values()[1:] if len(r) > 4}
    new = [r for r in out if (r[0], r[1], r[3], r[4]) not in have]
    if new:
        ws.append_rows(new, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    by = {}
    for r in out:
        a = by.setdefault(r[1] or "(unknown)", {"job": 0, "dev": 0})
        a["job" if r[2] == "job application" else "dev"] += 1
    lines = [f"Emails sent {day} (IST), per account:"] + [f"- {a}: {v['job']} job, {v['dev']} dev lead ({v['job'] + v['dev']} total)" for a, v in sorted(by.items())] + [f"Total {len(out)}. Full list: tab daily_sent_dump."]
    print("DUMP", " | ".join(lines))
    try:
        import notify
        notify.send("\n".join(lines))
    except Exception as e:
        print("DUMP telegram skipped:", type(e).__name__)


if __name__ == "__main__":
    main()
