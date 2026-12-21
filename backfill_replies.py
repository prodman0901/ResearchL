"""Fill the new columns of tab reply_drafts (their_reply, we_sent_subject, we_sent_body, company, kind) for rows written before they existed.
Each reply is found again in its mailbox by Message-ID (read-only, PEEK) and the email it answers is looked up in sent_log / dev_leads.
Logs carry counts only: this repo is public and the tab holds private mail."""
import imaplib, os, re
import tracker, mailer, reply_core
from replies import DRAFT_TAB, DRAFT_HEADER, _tab

MAX = int(os.getenv("BACKFILL_MAX", "200"))


def creds():
    out = {a["user"].lower(): a["pw"] for a in mailer.senders()}
    for pair in re.split(r"[;\n,]+", os.environ.get("DEV_SENDERS", "")):
        if ":" in pair:
            u, p = pair.split(":", 1); out[re.sub(r"[^a-z0-9@._+-]", "", u.strip().lower())] = re.sub(r"[^A-Za-z0-9]", "", p)
    return out


def find(box, mid):
    typ, data = box.search(None, "HEADER", "Message-ID", f'"{mid}"')
    ids = data[0].split() if typ == "OK" and data and data[0] else []
    if not ids:
        return None
    typ, d = box.fetch(ids[-1], "(BODY.PEEK[])")
    return reply_core.parse_message(d[0][1]) if typ == "OK" and d and d[0] else None


def main():
    sp = tracker.open_sheet().spreadsheet
    ws = _tab(sp, DRAFT_TAB, DRAFT_HEADER)
    rows = ws.get_all_values(); h = rows[0]
    ix = {c: i for i, c in enumerate(h)}
    need = [(n, r) for n, r in enumerate(rows[1:], start=2) if not (r + [""] * len(h))[ix["their_reply"]].strip() and (r + [""] * len(h))[ix["incoming_id"]].strip()][:MAX]
    print(f"BACKFILL {len(need)} reply rows without the response text")
    if not need:
        return
    ours = {}
    try:
        for r in mailer.load_log_rows(sp.worksheet(mailer.LOG_TAB)):
            if r.get("message_id"): ours[r["message_id"]] = (r.get("subject", ""), r.get("body", ""), r.get("company", "") or r.get("post_url", ""), "job")
    except Exception as e:
        print("BACKFILL sent_log unreadable:", type(e).__name__)
    try:
        for v in sp.worksheet("dev_leads").get_all_values()[1:]:
            d = dict(zip(__import__("devleads").HEADER, v))
            if d.get("message_id"): ours[d["message_id"]] = (d.get("subject", ""), d.get("body", ""), d.get("company", ""), "dev")
    except Exception as e:
        print("BACKFILL dev_leads unreadable:", type(e).__name__)
    pw, boxes, ups, found, missed = creds(), {}, [], 0, 0
    from gspread.utils import rowcol_to_a1
    c0 = ix["their_reply"] + 1
    for n, r in need:
        r = r + [""] * len(h)
        acct = r[ix["account"]].strip().lower()
        sub, body, co, kind = ours.get(r[ix["thread_id"]].strip(), ("", "", "", ""))
        text = ""
        if acct in pw:
            try:
                if acct not in boxes:
                    boxes[acct] = reply_core.connect(acct, pw[acct])
                m = find(boxes[acct], r[ix["incoming_id"]].strip())
                text = reply_core.strip_quotes(m["text"])[:3000] if m else ""
            except Exception as e:
                print("BACKFILL mailbox error:", type(e).__name__); boxes.pop(acct, None)
        if text: found += 1
        else: missed += 1
        if text or sub:
            ups.append({"range": f"{rowcol_to_a1(n, c0)}:{rowcol_to_a1(n, c0 + 4)}", "values": [[text or "(not found in the mailbox)", sub[:150], body[:600], co[:60], kind]]})
    for i in range(0, len(ups), 100):
        ws.batch_update(ups[i:i + 100], value_input_option="RAW")
    print(f"BACKFILL filled {len(ups)} rows: {found} responses found in the mailboxes, {missed} not found (moved, deleted or older than the mailbox keeps)")


if __name__ == "__main__":
    main()
