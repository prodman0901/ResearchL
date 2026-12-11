"""Sends dev-project outreach from tab dev_leads. OFF unless DEV_SEND=true and DEV_SENDERS (a separate Gmail) + DEV_NAME + DEV_PORTFOLIO are set.
Same follow-up days as job applications (1, 3, 7, 14, 30); a reply or bounce stops the chain. Every email carries an opt-out line."""
import os, random, re, smtplib, ssl, sys, time
from datetime import datetime, timedelta, timezone
import mailer
from devleads import HEADER, TAB

PITCH = {
 "ai_agents": ("custom AI agents, chatbots and MCP servers that plug into your existing tools", "an AI workflow that takes over a repetitive process"),
 "data_pipeline": ("ETL and data pipelines, dashboards and analytics", "a reliable data pipeline and dashboards your team can trust"),
 "automation": ("workflow automation that removes manual back-office work", "an automation for the manual work your team repeats every day"),
 "support_bot": ("support chatbots and helpdesk automation", "a support assistant that handles routine tickets"),
 "app_mvp": ("web and mobile apps, from MVP to production", "your product build, from MVP to launch"),
 "website": ("websites and landing pages that convert", "a fast, clean website or landing page"),
 "fde": ("forward-deployed engineering: custom integrations and implementations for your customers", "extra implementation capacity for customer-specific work"),
 "white_label": ("white-label development capacity for agencies", "overflow development capacity under your brand"),
}
FU = ["Quick follow-up on my note below. Happy to share a relevant example or do a free 20-minute scoping call.",
      "Following up once more. If it helps, I can send a short outline of how I'd approach {what}.",
      "A week on: still glad to help with {what}. A reply with just 'later' is fine too.",
      "Two weeks since my note. If priorities changed, no problem; if not, I'm happy to start with a small paid pilot.",
      "Last note from me on this. If {what} comes up later, you know where to find me. Thanks for your time."]


def ident():
    return {k: os.environ.get(k, "").strip() for k in ("DEV_NAME", "DEV_COMPANY", "DEV_PORTFOLIO", "DEV_PHONE")}


def first_email(l, me):
    what, short = PITCH.get(l["pitch"], PITCH["app_mvp"])[::-1]
    who = (l["name"] or "").split()[0].title() if l["name"] else "there"
    ctx = {"Funding": "Congratulations on the recent funding. ", "HN": "I saw your post on Hacker News. ", "Reddit": "I saw your post on Reddit. "}
    opener = next((v for k, v in ctx.items() if l["source"].startswith(k)), "")
    subj = f"{short.split(',')[0].capitalize()} for {l['company'] or 'your team'}"
    body = (f"Hi {who},\n\n{opener}I run a small team ({me['DEV_COMPANY'] or me['DEV_NAME']}) that builds {short}. "
            f"If you are working on {what}, I would be glad to help.\n\nExamples of our work: {me['DEV_PORTFOLIO']}\n\n"
            f"Worth a 20-minute call this week?\n\nThanks,\n{me['DEV_NAME']}\n{me['DEV_PHONE']}\n\n"
            f"If this is not relevant, reply 'no' and I will not write again.")
    return subj, body


def run(spreadsheet):
    me = ident()
    if os.getenv("DEV_SEND", "false").lower() != "true" or not (me["DEV_NAME"] and me["DEV_PORTFOLIO"]) or not os.getenv("DEV_SENDERS"):
        print("Dev outreach is OFF (set DEV_SEND=true, DEV_SENDERS, DEV_NAME, DEV_PORTFOLIO). Leads are still collected."); return
    accts = []
    for pair in re.split(r"[;\n,]+", os.environ["DEV_SENDERS"]):
        if ":" in pair:
            u, pw = pair.split(":", 1); accts.append((u.strip(), pw.strip().replace(" ", "")))
    ws = spreadsheet.worksheet(TAB)
    vals = ws.get_all_values()
    rows = []
    for i, v in enumerate(vals[1:], start=2):
        r = dict(zip(HEADER, v + [""] * len(HEADER))); r["_row"] = i; r["_orig"] = tuple(r[h] for h in HEADER); rows.append(r)
    cap = int(os.getenv("DEV_DAILY_MAX", "25")); sent = 0
    ist0 = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30)
    fu_cols = mailer.FU_COLS
    today = sum(1 for r in rows for c in ("first_sent",) + fu_cols if (mailer.parse_ts(r[c]) or ist0 - timedelta(1)) >= ist0)
    adapt = [{"to": r["email"], "status": r["status"], "first_sent": r["first_sent"], "_r": r} for r in rows]
    u0, p0 = accts[0]
    act = [a for a in adapt if a["status"] in mailer.ACTIVE]
    mailer.check_replies(act, mailer.ACTIVE, u0, p0); mailer.check_bounces(act, u0, p0)
    for a in act: a["_r"]["status"] = a["status"]
    try:
        sv = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()); sv.login(u0, p0)
    except Exception as e:
        print(f"[warn] dev sender cannot log in: {str(e)[:100]}"); return
    def stamp(r):
        from gspread.utils import rowcol_to_a1
        ws.update(range_name=f"A{r['_row']}:{rowcol_to_a1(r['_row'], len(HEADER))}", values=[[r[h] for h in HEADER]])
    for r in rows:
        if today + sent >= cap: break
        if r["status"] == "queued" and r["email"]:
            if mailer.blocked_company(r["email"], r["company"], r["signal"]): r["status"] = "skipped"; continue
            subj, body = first_email(r, me); msg = mailer.compose(r["email"], subj, body, sender=u0)
            kind = "first"
        else:
            nf = mailer.next_followup(r)
            if not nf: continue
            n = nf[1]; what = PITCH.get(r["pitch"], PITCH["app_mvp"])[1]
            msg = mailer.compose(r["email"], "Re: " + r["subject"], FU[n - 1].format(what=what) + f"\n\nThanks,\n{me['DEV_NAME']}",
                                 reply_to_id=r["message_id"] or None, sender=u0); kind = n
        try:
            sv.send_message(msg)
        except Exception as e:
            r["status"] = f"failed: {e}"[:100]; stamp(r); continue
        sent += 1
        if kind == "first":
            r.update(status="sent", first_sent=mailer.now(), message_id=msg["Message-ID"], subject=subj, body=body, sender=u0)
        else:
            r["status"], r[fu_cols[kind - 1]] = f"followup{kind} sent", mailer.now()
        stamp(r)
        time.sleep(random.uniform(40, 120))
    for r in rows:
        if tuple(r[h] for h in HEADER) != r["_orig"]: stamp(r)
    sv.quit(); print(f"Dev outreach: {sent} sent today run, {today} earlier today")


if __name__ == "__main__":
    import tracker
    run(tracker.open_sheet().spreadsheet)
