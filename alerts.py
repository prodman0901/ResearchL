"""Freelance-platform alert reader. You set email alerts on Upwork / Toptal / Contra / Freelancer / PeoplePerHour / Guru for your keywords
and send them to the Gmail in ALERT_USER (default: first DEV_SENDERS account). This reads those emails over IMAP, saves each job to tab
dev_leads (status 'alert: draft proposal') with a drafted proposal in the body column. YOU review and submit on the platform: nothing is
submitted or scraped from the platforms themselves."""
import email, imaplib, os, re, sys
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header

PLATFORMS = re.compile(r"upwork|toptal|contra\.com|freelancer\.com|peopleperhour|guru\.com|fiverr|arc\.dev|a\.team|gigster|malt\.", re.I)
LINK = re.compile(r"https?://[^\s<>\"')]+")
MIN_RE = re.compile(r"\$\s?([\d,]{4,})|₹\s?([\d,]{5,})|budget[^\n]{0,30}?([\d,]{4,})", re.I)


def draft(title, body, me):
    return (f"Hi,\n\nI read your post: \"{title[:120]}\". {me['DEV_COMPANY'] or me['DEV_NAME']} builds exactly this kind of work "
            f"(AI agents and MCP integrations, data pipelines, SaaS and apps, product strategy). A good first step is a short paid discovery to confirm "
            f"scope, architecture and a fixed price, then delivery in milestones.\n\nRelevant work: {me['DEV_PORTFOLIO']}\n\n"
            f"Could you share the budget range, timeline and any existing systems it must connect to?\n\nThanks,\n{me['DEV_NAME']}")


def main():
    import tracker, dev_send
    from devleads import HEADER, TAB
    me = dev_send.ident()
    pair = (os.environ.get("DEV_SENDERS", "").split(";")[0] or "").split(":", 1)
    user = (os.environ.get("ALERT_USER") or (pair[0].strip() if len(pair) == 2 else "")).strip().strip("'\"").lower()
    pw = re.sub(r"[^A-Za-z0-9]", "", os.environ.get("ALERT_PASSWORD") or (pair[1] if len(pair) == 2 else ""))     # quotes / spaces / dashes pasted around an app password
    if not user or not pw:
        print("Alerts: no ALERT_USER / DEV_SENDERS set, nothing to read"); return
    m = imaplib.IMAP4_SSL("imap.gmail.com")
    try:
        m.login(user, pw)
    except imaplib.IMAP4.error as e:                                 # a mailbox that cannot be read must not fail the run (and send a failure email)
        print(f"Alerts: cannot log in to {user.split('@')[0][:3]}***: {str(e)[:60]}; nothing read this time"); return
    m.select("INBOX")
    since = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%d-%b-%Y")
    typ, data = m.search(None, f"(SINCE {since})")
    sp = tracker.open_sheet().spreadsheet
    try:
        ws = sp.worksheet(TAB)
    except Exception:
        ws = sp.add_worksheet(TAB, 2000, len(HEADER)); ws.update(range_name="A1", values=[HEADER])
    urls = {r[7] for r in ws.get_all_values()[1:] if len(r) > 7}
    new = []
    for num in (data[0].split()[-150:] if typ == "OK" else []):
        t, msg = m.fetch(num, "(RFC822)")
        if t != "OK": continue
        em = email.message_from_bytes(msg[0][1])
        frm = str(make_header(decode_header(em.get("From", ""))))
        if not PLATFORMS.search(frm):
            continue
        subj = str(make_header(decode_header(em.get("Subject", ""))))
        body = ""
        for part in em.walk():
            if part.get_content_type() == "text/plain":
                body += part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "ignore")
        links = [l for l in LINK.findall(body) if PLATFORMS.search(l) and not re.search(r"unsubscribe|settings|preferences", l, re.I)]
        url = links[0] if links else ""
        if not url or url in urls:
            continue
        urls.add(url)
        plat = (PLATFORMS.search(frm).group(0)).split(".")[0].title()
        row = dict.fromkeys(HEADER, "")
        row.update(email="", status="alert: draft proposal", company=plat, pitch="", signal=(subj + " | " + re.sub(r"\s+", " ", body)[:140])[:200], source=f"Alert {plat}",
                   lead_url=url, subject=subj[:120], body=draft(subj, body, me), found=datetime.now(timezone.utc).strftime("%Y-%m-%d"), country="", tier="2")
        new.append([row[h] for h in HEADER])
    m.logout()
    if new:
        ws.append_rows(new)
    print(f"Alerts: {len(new)} new platform jobs saved with draft proposals (review and submit them yourself)")


if __name__ == "__main__":
    main()
