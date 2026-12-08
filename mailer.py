"""Emails my resume to addresses found in job posts. Safe by default (DRY_RUN)."""
import imaplib, json, mimetypes, os, re, smtplib, ssl
from datetime import datetime, timezone
from email.utils import make_msgid
from email.message import EmailMessage

DRY_RUN = os.getenv("DRY_RUN", "true").lower() != "false"
MAX_PER_RUN = int(os.getenv("MAX_EMAILS_PER_RUN", "15"))
MAX_EMAILS_PER_POST = 3     # more than this = a recruiter digest post: never emailed
PM_HEAD = re.compile(r"product manage|product owner|\bPM-?2\b|\bGPM\b", re.I)
SKIP = re.compile(r"(no-?reply|donotreply|support@|info@|privacy@|abuse@|unsubscribe)", re.I)
MAX_FOLLOWUPS = int(os.getenv("MAX_FOLLOWUPS_PER_RUN", "30"))
FOLLOWUP1_DAYS, FOLLOWUP2_DAYS = 1, 3        # days after the first email
LOG_TAB = "sent_log"
LOG_HEADER = ["to", "status", "first_sent", "followup1_sent", "followup2_sent",
              "author", "subject", "body", "post_url", "message_id"]

# ---- Generic follow-ups (same for everyone). Edit freely. -------------------
FOLLOWUP_1 = """Hi {first_name},

Just a quick follow-up on my application for the {role} role. I've attached my resume to the previous email and would love to know if there's anything else you need from my side.

Thanks,
{my_name}
{my_phone}
{my_linkedin}"""

FOLLOWUP_2 = """Hi {first_name},

Following up once more on my application for the {role} role. I remain very interested and happy to share work samples or find a time to speak. If the position has been filled, no worries at all, and I'd appreciate being kept in mind for future openings.

Best regards,
{my_name}
{my_phone}
{my_linkedin}"""
# -----------------------------------------------------------------------------


# ---- Prompt used to write each email (edit freely) -------------------------
SYSTEM_PROMPT = """You write short, genuine job-application emails for a candidate.
Rules:
- 90-130 words, plain text, no markdown, no emojis, no buzzwords.
- Open by referring to something specific from the recruiter's LinkedIn post
  (the role, team, company, or tech) so it clearly isn't a mass email.
- Use ONLY facts from CANDIDATE PROFILE. Never invent employers, skills, years or numbers.
- Reply {"skip": true, "reason": "<short reason>"} if ANY of these is true:
  * the role is intern, trainee, fresher, associate or APM level, or is not product management;
  * the post requires 7+ years of experience, or the role is Director, VP, Head or Principal level
    (PM, PM-2 / Product Manager II and Senior PM roles needing up to ~6 years are a good fit);
  * the role is clearly onsite/hybrid outside India and not remote;
  * the post is a list of many unrelated jobs and no single role is clearly a product manager role.
- Mention that the resume is attached. End with a polite one-line call to action.
- Greet by first name. Sign off with the candidate's name, phone and LinkedIn.
Return ONLY JSON: {"subject": "...", "body": "..."} or {"skip": true, "reason": "..."}."""

USER_PROMPT = """CANDIDATE PROFILE
Name: {my_name}
Target role: {role}
Experience: {experience_line}
Preferred locations: {locations}
Phone: {my_phone}
LinkedIn: {my_linkedin}

RECRUITER
First name: {first_name}

LINKEDIN POST
{post_text}"""
# -----------------------------------------------------------------------------


def ai_write(first, post_text, prof):
    """Returns the model's JSON as a dict."""
    from openai import OpenAI
    r = OpenAI(api_key=os.environ["OPENAI_API_KEY"]).chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0.4,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SYSTEM_PROMPT},
                  {"role": "user", "content": USER_PROMPT.format(
                      first_name=first, post_text=post_text[:3000], **prof)}])
    d = json.loads(r.choices[0].message.content)
    return d


def profile():
    return {"my_name": os.environ.get("MY_NAME", ""), "role": os.environ.get("TARGET_ROLE", "open"),
            "experience_line": os.environ.get("EXPERIENCE_LINE", "relevant experience for this role."),
            "locations": os.environ.get("TARGET_LOCATIONS", "India (Bangalore, Delhi NCR, Mumbai) or remote"),
            "my_phone": os.environ.get("MY_PHONE", ""), "my_linkedin": os.environ.get("MY_LINKEDIN", "")}



def compose(to, subject, body, resume=None, reply_to_id=None):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"], msg["To"] = os.environ["SMTP_USER"], to
    msg["Message-ID"] = make_msgid(domain=os.environ["SMTP_USER"].split("@")[-1])
    if reply_to_id:
        msg["In-Reply-To"] = msg["References"] = reply_to_id
    msg.set_content(body.strip() + "\n")
    if resume:
        ctype = mimetypes.guess_type(resume)[0] or "application/pdf"
        with open(resume, "rb") as f:
            msg.add_attachment(f.read(), maintype=ctype.split("/")[0],
                               subtype=ctype.split("/")[1], filename=os.path.basename(resume))
    return msg


def write_first(author, template, prof, post_text):
    """(subject, body), or ("SKIP", reason) if the model says skip."""
    first = (author or "").split()[0].title() if author else "there"
    if os.getenv("OPENAI_API_KEY"):
        try:
            d = ai_write(first, post_text, prof)
            if d.get("skip") or not d.get("body"):
                return ("SKIP", str(d.get("reason", "model skipped"))[:200])
            return ((d.get("subject") or f"Application for {prof['role']} - {prof['my_name']}").strip(), d["body"].strip())
        except Exception as e:
            print(f"[warn] OpenAI failed, using template: {e}")
    subject, _, body = template.format(first_name=first, **prof).partition("\n")
    return subject.removeprefix("Subject:").strip(), body.strip()


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")


def days_since(ts):
    try:
        return (datetime.now(timezone.utc).date() - datetime.strptime(ts[:10], "%Y-%m-%d").date()).days
    except ValueError:
        return -1


def check_replies(rows, active):
    """Mark rows 'replied' if the address has written back. Live mode only."""
    try:
        m = imaplib.IMAP4_SSL("imap.gmail.com")
        m.login(os.environ["SMTP_USER"], os.environ["SMTP_APP_PASSWORD"]); m.select("INBOX")
        for r in rows:
            if r["status"] in active:
                d = datetime.strptime(r["first_sent"][:10], "%Y-%m-%d").strftime("%d-%b-%Y")
                typ, data = m.search(None, f'(FROM "{r["to"]}" SINCE {d})')
                if typ == "OK" and data[0].split():
                    r["status"] = "replied"
        m.logout()
    except Exception as e:
        print(f"[warn] reply check failed (follow-ups still stop on manual 'stopped'): {e}")


def send_applications(spreadsheet, new_rows, header):
    ix = {h: i for i, h in enumerate(header)}
    try:
        log = spreadsheet.worksheet(LOG_TAB)
    except Exception:
        log = spreadsheet.add_worksheet(LOG_TAB, 2000, len(LOG_HEADER))
    vals = log.get_all_values()
    rows = [dict(zip(LOG_HEADER, v + [""] * len(LOG_HEADER))) for v in vals[1:] if v and v[0]]
    template = open(os.getenv("TEMPLATE", "email_template.txt")).read()
    resume, prof = os.getenv("RESUME_PATH", "resume.pdf"), profile()
    P = "DRY_RUN " if DRY_RUN else ""
    FIRST, F1, F2 = ("DRY_RUN" if DRY_RUN else "sent"), P + "followup1 sent", P + "followup2 sent"
    stats = {"first": 0, "f1": 0, "f2": 0}
    server = None
    if not DRY_RUN:
        server = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context())
        server.login(os.environ["SMTP_USER"], os.environ["SMTP_APP_PASSWORD"])

    def deliver(msg):
        if DRY_RUN: return "ok"
        try: server.send_message(msg); return "ok"
        except Exception as e: return f"failed: {e}"[:200]

    try:
        if not DRY_RUN:
            check_replies(rows, {FIRST, F1})
        # 1) follow-ups. Rows with status 'replied'/'stopped'/anything else are left alone.
        for r in rows:
            if stats["f1"] + stats["f2"] >= MAX_FOLLOWUPS: break
            age = days_since(r["first_sent"])
            kind = None
            if r["status"] == FIRST and age >= FOLLOWUP1_DAYS: kind, text, key = "f1", FOLLOWUP_1, F1
            elif r["status"] == F1 and age >= FOLLOWUP2_DAYS: kind, text, key = "f2", FOLLOWUP_2, F2
            if not kind: continue
            first = (r["author"] or "").split()[0].title() if r["author"] else "there"
            msg = compose(r["to"], "Re: " + re.sub(r"^(re:\s*)+", "", r["subject"], flags=re.I),
                          text.format(first_name=first, **prof), reply_to_id=r["message_id"] or None)
            res = deliver(msg)
            r["status"] = key if res == "ok" else res
            if res == "ok": r[{"f1": "followup1_sent", "f2": "followup2_sent"}[kind]] = now(); stats[kind] += 1
        # 2) going live: send the emails you reviewed during dry run, exactly as stored
        if not DRY_RUN:
            for r in rows:
                if r["status"] == "DRY_RUN" and stats["first"] < MAX_PER_RUN:
                    msg = compose(r["to"], r["subject"], r["body"], resume)
                    res = deliver(msg)
                    r["status"] = "sent" if res == "ok" else res
                    if res == "ok": r["first_sent"], r["message_id"] = now(), msg["Message-ID"]; stats["first"] += 1
        # 3) new emails from today's posts
        known = {r["to"].lower() for r in rows}
        for nr in new_rows:
            emails = [e.strip() for e in nr[ix["emails"]].split(",") if e.strip()]
            if not emails or len(emails) > MAX_EMAILS_PER_POST or not PM_HEAD.search(nr[ix["text"]][:300]):
                continue                      # digest posts / PM not in the headline: never emailed
            cands = [e for e in emails if not SKIP.search(e)]
            if not cands or stats["first"] >= MAX_PER_RUN: continue
            to = cands[0]                     # one email per post, to the first address only
            if to.lower() in known: continue
            known.add(to.lower())
            w = write_first(nr[ix["author"]], template, prof, nr[ix["text"]])
            rec = dict.fromkeys(LOG_HEADER, ""); rec.update(to=to, author=nr[ix["author"]], post_url=nr[ix["post_url"]])
            if w[0] == "SKIP":
                rec.update(status="skipped (not a fit)", body=w[1])
            else:
                msg = compose(to, w[0], w[1], resume)
                res = deliver(msg)
                rec.update(status=FIRST if res == "ok" else res, first_sent=now(),
                           subject=w[0], body=w[1], message_id=msg["Message-ID"])
                if res == "ok": stats["first"] += 1
            rows.append(rec)
    finally:
        if server: server.quit()
    log.clear()
    log.update(range_name="A1", values=[LOG_HEADER] + [[r[h] for h in LOG_HEADER] for r in rows])
    print(f"Mailer ({'DRY RUN' if DRY_RUN else 'LIVE'}): {stats['first']} first, {stats['f1']} follow-up 1, {stats['f2']} follow-up 2")
