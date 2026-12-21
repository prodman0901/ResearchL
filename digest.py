"""Daily digest email (08:00 IST): new job leads, new dev leads, new emails found, and everything reached out to in the last 24 hours.
Sent from SMTP_USER to DIGEST_TO (default: SMTP_USER itself). Read-only on the sheet; never contacts anyone else."""
import html, os, smtplib, ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import tracker

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime.now(timezone.utc)
SINCE = NOW - timedelta(hours=24)
MAXROWS = int(os.getenv("DIGEST_MAX_ROWS", "40"))


def when(s):
    """Sheet timestamps are UTC 'YYYY-MM-DD HH:MM' (or a bare date). Returns an aware datetime or None."""
    s = (s or "").strip()
    for fmt, n in (("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(s[:n], fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return None


def recent(s, date_only=False):
    d = when(s)
    if not d:
        return False
    return d.date() >= SINCE.date() if date_only or len(s.strip()) <= 10 else d >= SINCE


def tab(sp, name):
    try:
        return sp.worksheet(name).get_all_records()
    except Exception as e:
        print(f"[warn] tab {name}: {e}")
        return []


def table(rows, cols):
    if not rows:
        return "<p><i>none</i></p>"
    head = "".join(f"<th align=left style='padding:2px 8px;border-bottom:1px solid #ccc'>{html.escape(c)}</th>" for c, _ in cols)
    body = ""
    for r in rows[:MAXROWS]:
        body += "<tr>" + "".join(f"<td style='padding:2px 8px;vertical-align:top'>{v(r)}</td>" for _, v in cols) + "</tr>"
    more = f"<p><i>+ {len(rows) - MAXROWS} more in the sheet</i></p>" if len(rows) > MAXROWS else ""
    return f"<table style='border-collapse:collapse;font-size:13px'><tr>{head}</tr>{body}</table>{more}"


def link(url, text=None):
    url = (url or "").strip()
    return f"<a href='{html.escape(url)}'>{html.escape(text or url[:60])}</a>" if url.startswith("http") else html.escape(text or "")


def esc(x, n=80):
    return html.escape(str(x or "")[:n])


def main():
    ws = tracker.open_sheet()
    sp = ws.spreadsheet
    jobs = [r for r in ws.get_all_records() if recent(r.get("scraped_at", ""))]
    log = tab(sp, "sent_log")
    dev = tab(sp, "dev_leads")

    j_email = [r for r in jobs if str(r.get("emails", "")).strip()]
    j_top = sorted(jobs, key=lambda r: -(int(r.get("quality") or 0) if str(r.get("quality") or "").lstrip("-").isdigit() else 0))
    first = [r for r in log if recent(r.get("first_sent", ""))]
    fu = {n: [r for r in log if recent(r.get(c, ""))] for n, c in (("1", "followup1_sent"), ("2", "followup2_sent"), ("3", "followup3_sent"), ("4", "followup4_sent"), ("5", "followup5_sent"))}
    replied = [r for r in log if str(r.get("status", "")).startswith("replied")]
    bounced = [r for r in log if str(r.get("status", "")).startswith("bounced")]

    li_posts = [r for r in jobs if "linkedin.com/posts" in str(r.get("post_url", "")) or "linkedin.com/feed/update" in str(r.get("post_url", ""))]
    li_email = [r for r in li_posts if str(r.get("emails", "")).strip()]
    d_new = [r for r in dev if recent(str(r.get("found", "")), date_only=True)]
    d_li = [r for r in d_new if "linkedin" in str(r.get("source", "")).lower()]
    d_email = [r for r in d_new if str(r.get("email", "")).strip()]
    d_sent = [r for r in dev if recent(r.get("first_sent", ""))]
    d_fu = sum(1 for r in dev for c in ("followup1_sent", "followup2_sent", "followup3_sent", "followup4_sent", "followup5_sent") if recent(r.get(c, "")))
    by = {}
    for r in d_new:
        k = " ".join(str(r.get("source", "")).split(" ")[:2]) or "?"
        a = by.setdefault(k, [0, 0]); a[0] += 1; a[1] += 1 if str(r.get("email", "")).strip() else 0

    ist = NOW.astimezone(IST)
    h = [f"<h2>Lead digest, {ist.strftime('%a %d %b %Y, %H:%M')} IST</h2><p>Covers the last 24 hours.</p>",
         "<h3>Summary</h3><ul>"
         f"<li><b>Job leads:</b> {len(jobs)} new, {len(j_email)} with an email</li>"
         f"<li><b>LinkedIn posts (jobs):</b> {len(li_posts)} new, {len(li_email)} with an email (full list: tab posts_today)</li>"
         f"<li><b>LinkedIn posts (dev leads):</b> {len(d_li)} new (tab dev_leads_today)</li>"
         f"<li><b>Job emails sent:</b> {len(first)} first emails, follow-ups " + ", ".join(f"D{n}: {len(v)}" for n, v in zip(("1", "3", "7", "14", "30"), fu.values())) + "</li>"
         f"<li><b>Replies / bounces (all time):</b> {len(replied)} replied, {len(bounced)} bounced</li>"
         f"<li><b>Dev leads:</b> {len(d_new)} new, {len(d_email)} with an email</li>"
         f"<li><b>Dev emails sent:</b> {len(d_sent)} first emails, {d_fu} follow-ups</li></ul>"]
    h.append("<h3>New job leads with an email found</h3>" + table(j_email, [
        ("Quality", lambda r: esc(r.get("quality"), 5)), ("Role", lambda r: esc(r.get("role_type"), 25)), ("Company", lambda r: esc(r.get("company"), 35)),
        ("Email", lambda r: esc(r.get("emails"), 60)), ("Source", lambda r: esc(r.get("source"), 20)), ("Link", lambda r: link(r.get("post_url"), "open"))]))
    h.append("<h3>Top new job leads by quality (all, incl. no email)</h3>" + table(j_top[:25], [
        ("Quality", lambda r: esc(r.get("quality"), 5)), ("Role", lambda r: esc(r.get("role_type"), 25)), ("Company", lambda r: esc(r.get("company"), 35)),
        ("Status", lambda r: esc(r.get("status"), 30)), ("Source", lambda r: esc(r.get("source"), 20)), ("Link", lambda r: link(r.get("post_url"), "open"))]))
    h.append("<h3>New LinkedIn hiring posts (last 24 hours)</h3>" + table(li_posts[:40], [
        ("Role", lambda r: esc(str(r.get("text", "")).split("\n")[0].split("|")[0], 45)), ("Company", lambda r: esc(r.get("company"), 25)), ("City", lambda r: esc(r.get("city"), 14)),
        ("Reach", lambda r: esc(r.get("reach_via"), 14)), ("Contact", lambda r: esc(r.get("emails") or r.get("phones"), 34)), ("Link", lambda r: link(r.get("post_url"), "open"))]))
    h.append("<h3>Job applications emailed (first emails)</h3>" + table(first, [
        ("To", lambda r: esc(r.get("to"), 45)), ("Subject", lambda r: esc(r.get("subject"), 70)), ("From", lambda r: esc(r.get("sender"), 30)), ("Sent", lambda r: esc(r.get("first_sent"), 16))]))
    h.append("<h3>New dev leads with an email</h3>" + table(d_email, [
        ("Email", lambda r: esc(r.get("email"), 45)), ("Company", lambda r: esc(r.get("company"), 35)), ("Country", lambda r: esc(r.get("country"), 18)),
        ("Pitch", lambda r: esc(r.get("pitch"), 18)), ("Source", lambda r: esc(r.get("source"), 24)), ("Status", lambda r: esc(r.get("status"), 18)), ("Link", lambda r: link(r.get("lead_url"), "open"))]))
    h.append("<h3>New dev leads by source</h3>" + table(sorted(by.items(), key=lambda x: -x[1][0]), [("Source", lambda r: esc(r[0], 30)), ("New", lambda r: r[1][0]), ("With email", lambda r: r[1][1])]))
    h.append("<h3>Dev outreach sent (first emails)</h3>" + (table(d_sent, [
        ("To", lambda r: esc(r.get("email"), 45)), ("Company", lambda r: esc(r.get("company"), 35)), ("Pitch", lambda r: esc(r.get("pitch"), 18)),
        ("Country", lambda r: esc(r.get("country"), 18)), ("Subject", lambda r: esc(r.get("subject"), 60))]) if d_sent else "<p><i>none (dev outreach is off until DEV_SEND is set)</i></p>"))
    try:
        import learn
        L = learn.summary_lines(sp)
        if L: h.insert(1, "<h3>What is working (from replies so far)</h3><ul>" + "".join(f"<li>{esc(x, 200)}</li>" for x in L) + "</ul>")
    except Exception:
        L = []
    body = "<html><body style='font-family:Arial,sans-serif'>" + "".join(h) + "</body></html>"

    msg = EmailMessage()
    me = os.environ["SMTP_USER"]
    msg["From"], msg["To"] = me, os.getenv("DIGEST_TO") or me
    msg["Subject"] = f"Lead digest {ist.strftime('%d %b')}: {len(jobs)} job leads ({len(j_email)} emails), {len(d_new)} dev leads ({len(d_email)} emails), {len(first) + len(d_sent)} sent"
    msg.set_content(f"LinkedIn posts {len(li_posts)} ({len(li_email)} with email), dev LinkedIn {len(d_li)}; Job leads {len(jobs)} ({len(j_email)} with email); first emails sent {len(first)}; dev leads {len(d_new)} ({len(d_email)} with email); dev emails sent {len(d_sent)}. Open in an HTML mail client for the tables.")
    msg.add_alternative(body, subtype="html")
    import blocklist
    if blocklist.guard(msg):                              # the digest address is blocked: send the summary to Telegram instead
        import notify
        notify.send(msg["Subject"] + "\n" + msg.get_body(preferencelist=("plain",)).get_content() + ("\n\nWhat is working:\n- " + "\n- ".join(L[:6]) if L else ""))
        print("digest address is blocked: summary sent to Telegram instead")
        return
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as s:
        s.login(me, os.environ["SMTP_APP_PASSWORD"].replace(" ", ""))
        s.send_message(msg)
    print(f"digest sent: jobs {len(jobs)}/{len(j_email)} email, first {len(first)}, dev new {len(d_new)}/{len(d_email)} email, dev sent {len(d_sent)}")


if __name__ == "__main__":
    main()
