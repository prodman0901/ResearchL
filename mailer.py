"""Emails my resume to addresses found in job posts. Sends automatically; set DRY_RUN=true to only draft."""
import imaplib, json, mimetypes, os, random, re, smtplib, ssl, time
from datetime import datetime, timedelta, timezone
from email.utils import make_msgid
from email.message import EmailMessage

from roles import PHARMA_RE, ROLE_RE, blocked_company, excluded

DRY_RUN = os.getenv("DRY_RUN", "false").lower() != "false"
MAX_PER_RUN = int(os.getenv("MAX_EMAILS_PER_RUN", "100"))
STATS = {"first": 0, "f1": 0, "f2": 0, "skipped": 0}   # read by tracker.log_run
OPENAI = {"usd": 0.0}                                  # running OpenAI cost this run (gpt-4o-mini prices by default)
MAX_EMAILS_PER_POST = 3     # more than this = a recruiter digest post: never emailed
PM_HEAD = ROLE_RE
PHARMA = PHARMA_RE
SKIP = re.compile(r"(no-?reply|donotreply|support@|info@|privacy@|abuse@|unsubscribe)", re.I)
MAX_FOLLOWUPS = int(os.getenv("MAX_FOLLOWUPS_PER_RUN", "100"))
# MAIL_MODE=queue (default): the daily tracker run only WRITES emails to sent_log as "queued"; the hourly
# send.yml workflow (send_queue.py -> send_due) then sends a few each hour, spread over 24 hours.
# MAIL_MODE=now: send everything during the tracker run (old behaviour, batched below).
QUEUE = os.getenv("MAIL_MODE", "queue").lower() != "now"
HOURLY_MAX = int(os.getenv("HOURLY_MAX", "8"))               # emails per hourly run
DAILY_MAX_TOTAL = int(os.getenv("DAILY_MAX_TOTAL", "100"))   # first emails + follow-ups in any 24 h
RAMP_START = int(os.getenv("RAMP_START", "50"))              # day-1 cap; grows by RAMP_STEP per day (warm-up)
RAMP_STEP = int(os.getenv("RAMP_STEP", "10"))
RAMP_START_DATE = os.getenv("RAMP_START_DATE", "2026-12-09")  # IST date of the first full day at RAMP_START; +RAMP_STEP/day after
FIRST_PER_ACCT = int(os.getenv("FIRST_EMAILS_PER_ACCOUNT_DAY", "40"))   # new (first) emails per sending account per IST day; follow-ups and check-ins do not count here
MAX_PER_DOMAIN = int(os.getenv("MAX_PER_DOMAIN_24H", "2"))   # never hit one company's inbox more than this
SEND_WINDOW_IST = os.getenv("SEND_WINDOW_IST") or "8-21"       # e.g. "8-21" to send only in office hours (IST)
GAP_MIN, GAP_MAX = float(os.getenv("GAP_MIN_SECS", "30")), float(os.getenv("GAP_MAX_SECS", "120"))
ADDR_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

# Sending is paced like a person would: small batches, random gaps, a longer rest between batches.
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "20"))              # emails per batch
DELAY_MIN = float(os.getenv("SEND_DELAY_MIN_SECS", "6"))     # random gap between emails inside a batch
DELAY_MAX = float(os.getenv("SEND_DELAY_MAX_SECS", "14"))
BATCH_PAUSE = float(os.getenv("BATCH_PAUSE_SECS", "90"))     # rest between batches
FOLLOWUP1_DAYS, FOLLOWUP2_DAYS = 1, 3        # days after the first email
FOLLOWUP3_DAYS, FOLLOWUP4_DAYS, FOLLOWUP5_DAYS = 7, 14, 30
FOLLOWUP6_DAYS, FOLLOWUP7_DAYS = 60, 90      # 'any other roles open?' notes for threads that never replied; the route ends after #7
FU_COLS = ("followup1_sent", "followup2_sent", "followup3_sent", "followup4_sent", "followup5_sent", "followup6_sent", "followup7_sent")
FU_DAYS = (FOLLOWUP1_DAYS, FOLLOWUP2_DAYS, FOLLOWUP3_DAYS, FOLLOWUP4_DAYS, FOLLOWUP5_DAYS, FOLLOWUP6_DAYS, FOLLOWUP7_DAYS)
N_FOLLOWUPS = len(FU_DAYS)
MIN_GAP_DAYS = {6: 14, 7: 30}                # least days since the previous follow-up: a thread already older than 60 days gets #6 now and #7 a normal interval later, never both in one go
ACTIVE = {"sent"} | {f"followup{i} sent" for i in range(1, N_FOLLOWUPS)}   # statuses that still get a next follow-up (and reply/bounce checks)


def next_followup(r, today=None):
    """('f1'..'f7', n) when this row is due its next follow-up (days counted from the first email), else None. Only threads that never replied are on
    this route; soft-no threads use the check-in lane (next_checkin) instead and have a different status, so they never get #6 / #7."""
    today = today or datetime.now(timezone.utc)
    st, age = r.get("status", ""), days_since(r.get("first_sent", ""), today)
    na = r.get("next_action") or ""
    if na.startswith("postpone:") and today.strftime("%Y-%m-%d") < na[9:19]:
        return None                    # they asked us to come back later (reply_core.triage_rows): wait for that date
    for n in range(1, N_FOLLOWUPS + 1):
        if st == ("sent" if n == 1 else f"followup{n-1} sent"):
            if age < FU_DAYS[n - 1]:
                return None
            prev = r.get(FU_COLS[n - 2]) if n > 1 else ""
            if n in MIN_GAP_DAYS and prev and days_since(prev, today) < MIN_GAP_DAYS[n]:
                return None
            return (f"f{n}", n)
    return None
def next_checkin(r):
    """n (1..3) when a soft-no thread ('no roles right now') is due its check-in at day 14 / 30 / 60 from first_sent, else None. Threads with no reply never get this."""
    import reply_core
    return reply_core.checkin_due(r)


def all_stamps(r):
    """Every send timestamp of a thread: first email, the five follow-ups, and soft-no check-ins (all count toward the daily caps)."""
    import reply_core
    return [r[c] for c in ("first_sent",) + FU_COLS if r.get(c)] + reply_core.checkin_stamps(r)


LOG_TAB = "sent_log"
LOG_HEADER = ["to", "status", "first_sent", "followup1_sent", "followup2_sent",
              "author", "subject", "body", "post_url", "message_id", "sender",
              "followup3_sent", "followup4_sent", "followup5_sent", "reply_class", "reply_at", "next_action", "checkin_log", "followup6_sent", "followup7_sent"]

# ---- Generic follow-ups (same for everyone). Edit freely. -------------------
FOLLOWUP_1 = """Hi {first_name},

Just a quick follow-up on my application for the {role} role{at_company}. I've attached my resume to the previous email and would love to know if there's anything else you need from my side.

Thanks,
{my_name}
{my_phone}
{my_linkedin}"""

FOLLOWUP_2 = """Hi {first_name},

Following up once more on my application for the {role} role{at_company}. I remain very interested and happy to share work samples or find a time to speak. If the position has been filled, no worries at all, and I'd appreciate being kept in mind for future openings.

Best regards,
{my_name}
{my_phone}
{my_linkedin}"""

FOLLOWUP_3 = """Hi {first_name},

A week on, I wanted to check whether the {role} role{at_company} is still open. I'd be glad to share anything that helps, such as work samples, references or a short call, whenever suits you.

Thanks,
{my_name}
{my_phone}
{my_linkedin}"""

FOLLOWUP_4 = """Hi {first_name},

Two weeks since my application for the {role} role{at_company}, so a gentle nudge in case it got buried. If the team is still hiring I'd love a conversation, and if priorities have changed, a quick note either way would help.

Best regards,
{my_name}
{my_phone}
{my_linkedin}"""

FOLLOWUP_5 = """Hi {first_name},

A last note on the {role} role{at_company}. If it's still open or similar roles come up in the coming months, I'd be happy to talk. I won't write again after this. Thank you for your time.

Best regards,
{my_name}
{my_phone}
{my_linkedin}"""
FOLLOWUP_6 = """Hi {first_name},

It has been a couple of months since my application{at_company}, so I wanted to ask something broader: are there any other roles open, product or adjacent, that could suit me? I would be glad to send an updated resume.

If you would rather I did not write again, just reply stop and I won't write again.

Thanks,
{my_name}
{my_phone}
{my_linkedin}"""

FOLLOWUP_7 = """Hi {first_name},

A final note from me, three months on. If any new roles{at_company} have opened up, product or adjacent, I would love to hear about them; if not, thank you for your time and I will leave it there.

Just reply stop and I won't write again.

Best regards,
{my_name}
{my_phone}
{my_linkedin}"""
# -----------------------------------------------------------------------------


# ---- Candidate fact bank: profile.md (edit that file to add employers/projects). ----
# GPT may ONLY use facts from it, and picks the entries that match each JD.
def _load_facts():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.getenv("PROFILE_PATH", os.path.join(here, "profile.md")), encoding="utf-8") as f:
        # drop comment lines (# ...) but keep "## Employer" headings
        return "\n".join(l for l in f.read().splitlines() if not re.match(r"#(?!#)", l))


CANDIDATE_FACTS = _load_facts()

# ---- Prompt used to write each email (edit freely) -------------------------
SYSTEM_PROMPT = """You write short, high-impact job-application emails for a candidate.
Return ONLY JSON with these fields:
  "role_title": the exact role title from the post (e.g. "Senior Product Manager"),
  "opening": 1-2 sentences, max 35 words. Name the role (and the company if known) and one
             specific thing from the post (product, problem, domain, tech) that interests the candidate.
  "bullets": the "Why me" bullets, 3 (max 4), each max 25 words,
  "used": list of the employers/projects you drew on, e.g. ["Lokal", "Diylar"],
  "closing": one line, max 20 words: resume attached, happy to talk.

Rules for "bullets":
- First read the post and list its 3 main requirements. Then, in CANDIDATE FACTS, pick the employer/project
  entries whose "Relevant for" tags best match them, and use ONLY those (e.g. payments/fintech JD -> Lokal
  payments + Diylar; B2B SaaS/AI JD -> Spyne.ai; early-stage/0-to-1 JD -> Melooha/Sahi; growth/P&L/founder's
  office JD -> Lokal P&L and pricing). Say what Yatharth did and the outcome, in the JD's own words.
- Each bullet answers a specific requirement or theme in the post/JD. Mirror the JD's own words
  (e.g. fintech, payments, lending, AI, growth, B2B SaaS, marketplace, experimentation, SQL).
- Lead with the outcome and the numbers, then the how. Crisp and punchy, no filler, no buzzwords.
- Order by relevance to this JD, strongest first.
- Use ONLY CANDIDATE FACTS. Copy numbers exactly. Never invent or round up numbers, employers, tools,
  domains or years. If the JD asks for something no fact supports, simply do not mention it.
Plain text only: no markdown, no emojis, no bullet characters inside the strings.

The post has already been judged relevant by code. The role may be product, strategy,
partnerships, investment, growth or business; adapt the bullets to that kind of role. Never refuse and never return a skip: always write the
email. Missing requirements are not a reason to hold back: lead with the closest facts (payments, fintech, Diylar
BFSI/loans, marketplace, AI) and never claim experience that is not in CANDIDATE FACTS."""

USER_PROMPT = """CANDIDATE PROFILE
Name: {my_name}
Current title: Product Manager (PM-2) at Lokal
Preferred locations: {locations}

CANDIDATE FACTS (the only facts you may use)
{facts}

RECRUITER
First name: {first_name}

LINKEDIN POST
{post_text}

REGION TONE (style only; never change facts)
{tone}"""
# -----------------------------------------------------------------------------

NUM_RE = re.compile(r"\d+(?:\.\d+)?")
FACT_NUMS = set(NUM_RE.findall(CANDIDATE_FACTS))


def numbers_ok(bullet):
    """Guard against made-up numbers: every number in a bullet must exist in the fact bank."""
    return all(n in FACT_NUMS for n in NUM_RE.findall(bullet))


def _tone_text(post_text):
    import tone
    key = tone.detect(post_text)
    t = tone.hint(key) or "Tone: professional and concise."
    auth = os.environ.get("WORK_AUTH_LINE", "").strip()
    if auth and key != "default":
        t += f" Mention once, briefly and truthfully: {auth}"
    return t


def _country_tone(country):
    """Greeting / sign-off / spelling / length conventions of the recipient's country (country_profiles.py); empty if unavailable."""
    import reply_core
    b = reply_core.tone_block(country)
    return ("\n\n" + b) if b else ""


SPEC_RE = re.compile(r"\(open application\)", re.I)
SPEC_NOTE = ("IMPORTANT: NO ROLE IS ADVERTISED at this company. This is a speculative approach to a company that has just raised money or "
             "launched something (the news is in the post below). Set role_title to exactly 'Product Manager'. The opening must say, in one clause, "
             "what impressed you about the news, then that you would like to be considered for product roles as the team grows. Never say or imply a "
             "role is open. The closing asks for a short call or to be kept in mind.\n\n")


def ai_write(first, post_text, prof, country=""):
    """Returns the model's JSON as a dict."""
    from openai import OpenAI
    if SPEC_RE.search(post_text[:200]):
        post_text = SPEC_NOTE + post_text
    r = OpenAI(api_key=os.environ["OPENAI_API_KEY"]).chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0.3,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SYSTEM_PROMPT},
                  {"role": "user", "content": USER_PROMPT.format(
                      first_name=first, post_text=post_text[:3000], facts=CANDIDATE_FACTS.strip(),
                      tone=_tone_text(post_text) + _country_tone(country), **prof)}])
    u = getattr(r, "usage", None)
    if u:
        OPENAI["usd"] += (u.prompt_tokens * float(os.getenv("OPENAI_IN_PER_M", "0.15"))
                          + u.completion_tokens * float(os.getenv("OPENAI_OUT_PER_M", "0.60"))) / 1e6
    return json.loads(r.choices[0].message.content)


def render(first, d, prof, spec=False, country=""):
    """Assemble the email from GPT's parts so the layout is always the same."""
    bullets = [b.strip().lstrip("-•* ") for b in d.get("bullets", []) if str(b).strip()]
    bullets = [b for b in bullets if numbers_ok(b)][:4]
    if len(bullets) < 2 or not d.get("opening"):
        raise ValueError("model output unusable (too few valid bullets)")
    role = (d.get("role_title") or prof["role"]).strip()
    head = f"Why I could add value as a {role}:" if spec else f"Why I'm a strong fit for the {role} role:"
    import reply_core
    body = (f"{reply_core.greeting_for(country, first)}\n\n{d['opening'].strip()}\n\n"
            f"{head}\n"
            + "\n".join(f"\u2022 {b}" for b in bullets)
            + f"\n\n{(d.get('closing') or 'My resume is attached. Happy to talk whenever suits you.').strip()}"
            f"\n\nIf this isn't the right fit, just reply and I won't follow up."
            f"\n\n{reply_core.closing_for(country)}\n{prof['my_name']}\n{prof['my_phone']}\n{prof['my_linkedin']}")
    return (f"{role} | {prof['my_name']}" if spec else f"Application: {role} | {prof['my_name']}"), reply_core.spell(body, country)


def profile():
    return {"my_name": os.environ.get("MY_NAME", ""), "role": os.environ.get("TARGET_ROLE", "open"),
            "experience_line": os.environ.get("EXPERIENCE_LINE", "relevant experience for this role."),
            "locations": os.environ.get("TARGET_LOCATIONS", "India (Bangalore, Delhi NCR, Mumbai) or remote"),
            "my_phone": (os.environ.get("MY_PHONE", "") or "8951278334"), "my_linkedin": (os.environ.get("MY_LINKEDIN", "") or "https://in.linkedin.com/in/yatharth-jain-")}



def senders():
    """Sending accounts: SMTP_USER first, then any in SENDERS ('a@gmail.com:apppass;b@gmail.com:apppass')."""
    _clean = lambda p: re.sub(r"[^A-Za-z0-9]", "", p or "")        # quotes / spaces / dashes pasted around an app password break the IMAP login (reply and bounce checks)
    out = [{"user": os.environ["SMTP_USER"].strip().strip("'\""), "pw": _clean(os.environ["SMTP_APP_PASSWORD"])}]
    for pair in re.split(r"[;\n,]+", os.environ.get("SENDERS", "")):
        if ":" in pair:
            u, pw = pair.split(":", 1)
            u, pw = u.strip().strip("'\""), _clean(pw)
            if "@" in u and pw and u.lower() not in {o["user"].lower() for o in out}:
                out.append({"user": u, "pw": pw})
    return out


def compose(to, subject, body, resume=None, reply_to_id=None, sender=None):
    msg = EmailMessage()
    sender = sender or os.environ["SMTP_USER"]
    msg["Subject"] = subject
    msg["From"], msg["To"] = sender, to
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    if reply_to_id:
        msg["In-Reply-To"] = msg["References"] = reply_to_id
    msg.set_content(body.strip() + "\n")
    if resume:
        ctype = mimetypes.guess_type(resume)[0] or "application/pdf"
        with open(resume, "rb") as f:
            msg.add_attachment(f.read(), maintype=ctype.split("/")[0],
                               subtype=ctype.split("/")[1], filename=os.getenv("RESUME_FILENAME", "Yatharth Resume.pdf"))
    return msg


def greeting_name(author, to):
    """First name for 'Hi X': the author, unless the address clearly belongs to someone else
    (e.g. a recruiter posts and says 'reach out to vibhor.gupta@glance.com')."""
    a = (author or "").split()[0].title() if author else ""
    local = re.split(r"[^a-z]", to.split("@")[0].lower())
    if a and a.lower() in local:
        return a
    cand = local[0] if "." in to.split("@")[0] and local and len(local[0]) >= 3 and local[0] not in {"hr", "careers", "jobs", "talent", "recruitment", "hiring"} else ""
    if cand and not (a and to.split("@")[0].lower().startswith(a.lower()[:3])):
        return cand.title()
    return a or "there"


OPENAI_DEAD = {"v": False}      # set once OpenAI reports no credit / quota: stop calling it, use the personalised template


def _role_from_text(text, default):
    import roles
    head = (text or "").strip().split("\n")[0][:160]
    m = roles.ROLE_RE.search(head)
    if not m:
        return default
    return re.sub(r"\s*\(open application\)", "", re.sub(r"\s+", " ", head.split(" at ")[0].split(" | ")[0].split(" - ")[0])).strip(" :-|") or default


def write_first(author, template, prof, post_text, to="", company="", country=""):
    """(subject, body). GPT only writes the text; relevance is decided in code.
    If OpenAI is unavailable or out of credit, a fixed template is filled with the first name, role and company."""
    first = greeting_name(author, to)
    if os.getenv("OPENAI_API_KEY") and not OPENAI_DEAD["v"]:
        try:
            d = ai_write(first, post_text, prof, country)
            return render(first, d, prof, spec=bool(SPEC_RE.search(post_text[:200])), country=country)
        except Exception as e:
            print(f"[warn] OpenAI failed, using template: {e}")
            if re.search(r"quota|billing|insufficient|credit|429|rate.?limit|exceeded", str(e), re.I):
                OPENAI_DEAD["v"] = True
    role = _role_from_text(post_text, prof["role"])
    try:                                                        # no model: assemble the email from verified facts chosen by what the post asks for
        import personalise
        return personalise.build(first, post_text, prof, role, (company or "").strip(), country)
    except Exception as e:
        print(f"[warn] personalised template failed, using the plain one: {e}")
    comp = (company or "").strip() or "your company"
    import tone
    region = tone.detect(post_text)
    opening = tone.opening(region, role, comp)
    auth = os.environ.get("WORK_AUTH_LINE", "").strip()          # e.g. "I am based in India and would need employer sponsorship."
    if auth and region != "default":
        opening += " " + auth
    subject, _, body = template.format(first_name=first, role=role, company=comp, opening=opening,
                                       **{k: v for k, v in prof.items() if k != "role"}).partition("\n")
    return subject.removeprefix("Subject:").strip(), body.strip()


def status_text(r):
    """Human-readable status for the main tracker sheet, from a sent_log row."""
    s, d = r.get("status", ""), (r.get("first_sent") or "")[:10]
    if s == "opted_out": return "Opted out (never contact again)"
    if s == "suppressed": return "Suppressed (opted out)"
    if s == "no_roles_now": return "No roles now; check-in " + ((r.get("next_action") or "").split(":")[-1] if (r.get("next_action") or "").startswith("checkin") else "done")
    if s == "not_interested": return "Not interested (stopped)"
    if s == "replied": return "Replied"
    if s == "queued": return "Queued to send (spread over 24h)"
    if s == "bounced": return "Bounced (bad address)"
    if s == "stopped": return "Stopped (manual)"
    if s.startswith("DRY_RUN"): return "Drafted (dry run, not sent)"
    if s.endswith("followup7 sent"): return "Follow-up 7 sent (done)"
    if s.endswith("followup6 sent"): return "Follow-up 6 sent"
    if s.endswith("followup5 sent"): return "Follow-up 5 sent"
    if s.endswith("followup4 sent"): return "Follow-up 4 sent"
    if s.endswith("followup3 sent"): return "Follow-up 3 sent"
    if s.endswith("followup2 sent"): return "Follow-up 2 sent"
    if s.endswith("followup1 sent"): return "Follow-up 1 sent"
    if s == "sent": return f"Emailed {d}"
    if s.startswith("DRY_RUN"): return "Drafted (dry run, not sent)"
    if s.startswith("skipped"): return "Skipped: " + (r.get("body") or "not a fit")[:60]
    if s.startswith("failed"): return "Send failed: " + s[7:60]
    return s


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")


def days_since(ts, today=None):
    try:
        return ((today or datetime.now(timezone.utc)).date() - datetime.strptime(ts[:10], "%Y-%m-%d").date()).days
    except ValueError:
        return -1


def check_replies(rows, active, user=None, pw=None):
    """Mark rows 'replied' if the address has written back. Live mode only."""
    try:
        m = imaplib.IMAP4_SSL("imap.gmail.com")
        m.login(user or os.environ["SMTP_USER"], pw or os.environ["SMTP_APP_PASSWORD"]); m.select("INBOX")
        for r in rows:
            if r["status"] in active:
                d = datetime.strptime(r["first_sent"][:10], "%Y-%m-%d").strftime("%d-%b-%Y")
                typ, data = m.search(None, f'(FROM "{r["to"]}" SINCE {d})')
                if typ == "OK" and data[0].split():
                    r["status"] = "replied"
        m.logout()
    except Exception as e:
        print(f"[warn] reply check failed (follow-ups still stop on manual 'stopped'): {e}")


def parse_ts(ts):
    try:
        return datetime.strptime((ts or "")[:16], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def check_bounces(rows, user=None, pw=None, spreadsheet=None):
    """Mark addresses that bounced (mailer-daemon replies, last 7 days) so nothing more is sent to them. Reads the FAILED RECIPIENT of each bounce
    (not every address in the text), and puts permanent failures on the do-not-contact list."""
    try:
        import emailcheck
        m = imaplib.IMAP4_SSL("imap.gmail.com")
        m.login(user or os.environ["SMTP_USER"], pw or os.environ["SMTP_APP_PASSWORD"]); m.select("INBOX", readonly=True)
        d = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%d-%b-%Y")
        typ, data = m.search(None, f'(FROM "mailer-daemon" SINCE {d})')
        bad, perm = set(), set()
        for num in (data[0].split()[-200:] if typ == "OK" else []):
            t, msg = m.fetch(num, "(BODY.PEEK[])")
            if t == "OK" and msg and msg[0] and isinstance(msg[0], tuple):
                a, permanent = emailcheck.failed_recipient(msg[0][1])
                if a:
                    bad.add(a)
                    if permanent: perm.add(a)
        m.logout()
        newly = []
        for r in rows:
            if r["to"].lower() in bad and r["status"] in ACTIVE:
                r["status"] = "bounced"; newly.append(r["to"].lower())
        hard = [a for a in newly if a in perm]
        if hard and spreadsheet is not None:
            try:
                import suppression
                suppression.add(spreadsheet, [(a, "bounced: address not found") for a in hard], "bounce")
            except Exception as e:
                print(f"[warn] could not add bounced addresses to the do-not-contact list: {str(e)[:60]}")
    except Exception as e:
        print(f"[warn] bounce check failed: {e}")


def checkin_message(r, n, user, pw, country, prof, style=""):
    """(subject, body) of soft-no check-in n for this thread, written from the whole thread (original email, our follow-ups, their reply)."""
    import reply_core
    first = greeting_name(r["author"], r["to"])
    first = "" if first.lower() in ("there", "team", "hiring team", "") else first
    since = reply_core._ts(r["first_sent"]) or (datetime.now(timezone.utc) - timedelta(days=70))
    thread = reply_core.fetch_thread(user, pw, r["to"], since) if os.getenv("OPENAI_API_KEY") else []
    their = next((x["text"] for x in reversed(thread) if x["who"] == "them"), "")
    sign = f"{reply_core.closing_for(country)}\n{prof['my_name']}\n{prof['my_phone']}\n{prof['my_linkedin']}"
    body, _ = reply_core.write_reply("checkin", their, first, sign, CANDIDATE_FACTS, style, kind="checkin", step=n,
                                     what=reply_core.role_from_subject(r["subject"], prof["role"]), thread=thread, orig=(r["subject"], r["body"]), country=country)
    return "Re: " + re.sub(r"^(re:\s*)+", "", r["subject"], flags=re.I), body


def send_due(spreadsheet):
    """Hourly sender: sends follow-ups that are due, then queued first emails, within hourly / daily limits."""
    log = spreadsheet.worksheet(LOG_TAB)
    rows = load_log_rows(log)
    import suppression
    sup = suppression.load(spreadsheet)                      # permanent do-not-contact list (opt-outs)
    queued = [r for r in rows if r["status"] == "queued"]
    ist_hour = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).hour
    lo, hi = (int(x) for x in SEND_WINDOW_IST.split("-"))
    if DRY_RUN:
        print(f"DRY RUN: {len(queued)} emails queued, nothing sent"); return rows
    accts = senders(); primary = accts[0]["user"].lower()
    own = lambda r: (r.get("sender") or primary).lower()
    pw_for = {a["user"].lower(): a["pw"] for a in accts}
    try:                                                             # after the day-3 follow-up: read the reply (if any) before the next follow-up goes
        import reply_core
        n_tri = reply_core.triage_rows(rows, lambda r: r["to"], lambda r: bool(next_followup(r) or next_checkin(r)), lambda r: (own(r), pw_for.get(own(r), accts[0]["pw"])))
        flagged = [r for r in rows if r.get("_suppress")]
        if flagged:
            suppression.add(spreadsheet, [(r["to"], "opt-out reply") for r in flagged], "follow-up triage")
            sup |= {r["to"].lower() for r in flagged}
        if n_tri:
            print(f"Reply triage: {n_tri} threads read before their next follow-up "
                  f"(opted out {len(flagged)}, soft no {sum(1 for r in rows if r.get('_triaged') and r['status'] == 'no_roles_now')}, "
                  f"handed to the reply engine {sum(1 for r in rows if r.get('_triaged') and r['next_action'] == 'engine')}, "
                  f"postponed {sum(1 for r in rows if r.get('_triaged') and (r['next_action'] or '').startswith('postpone'))})")
    except Exception as e:
        print(f"[warn] reply triage skipped ({type(e).__name__})")
    for a in accts:                                                  # each mailbox checks the replies/bounces of its own emails
        mine = [r for r in rows if own(r) == a["user"].lower()]
        check_replies([r for r in mine if not r.get("_triaged")], ACTIVE, a["user"], a["pw"]); check_bounces(mine, a["user"], a["pw"], spreadsheet)
    now_utc = datetime.now(timezone.utc)
    stamps = [(parse_ts(t), r["to"]) for r in rows for t in all_stamps(r)]
    kinds = [(parse_ts(r[c]), c) for r in rows for c in ("first_sent",) + FU_COLS if r[c]]
    last24 = [(t, a) for t, a in stamps if t and now_utc - t < timedelta(hours=24)]
    ist_now = now_utc + timedelta(hours=5, minutes=30)
    day_start = ist_now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30)
    today = [(t, a) for t, a in stamps if t and t >= day_start]        # sent since IST midnight
    try:
        ramp_days = max(0, (ist_now.date() - datetime.strptime(RAMP_START_DATE, "%Y-%m-%d").date()).days)
    except ValueError:
        ramp_days = 0
    cap = min(DAILY_MAX_TOTAL, RAMP_START + RAMP_STEP * ramp_days)          # warm-up ramp, per sending account per IST day
    sent_by = {a["user"].lower(): 0 for a in accts}
    for r in rows:
        for ts in all_stamps(r):
            t = parse_ts(ts)
            if t and t >= day_start:
                sent_by[own(r)] = sent_by.get(own(r), 0) + 1
    hour_by = {u: 0 for u in sent_by}
    first_by = {u: 0 for u in sent_by}                                # first emails sent today (IST) per account: the 40-a-day limit counts only these
    for r in rows:
        t = parse_ts(r.get("first_sent") or "")
        if t and t >= day_start:
            first_by[own(r)] = first_by.get(own(r), 0) + 1
    # New sending accounts warm up on their own: NEW_START a day from NEW_DATE, +RAMP_STEP/day, never above the main cap.
    try:
        nd = (ist_now.date() - datetime.strptime(os.getenv("NEW_ACCT_DATE", "2026-12-11"), "%Y-%m-%d").date()).days
    except ValueError:
        nd = 0
    new_cap = min(cap, int(os.getenv("NEW_ACCT_START", "20")) + RAMP_STEP * max(0, nd))
    main_user = accts[0]["user"].lower()
    cap_of = lambda u: cap if u == main_user else new_cap
    left = lambda u: min(HOURLY_MAX - hour_by[u], cap_of(u) - sent_by[u])         # what this account may still send this hour
    room = sum(max(left(u), 0) for u in sent_by)
    domains = {}
    for _, a in last24:
        domains[a.split("@")[-1].lower()] = domains.get(a.split("@")[-1].lower(), 0) + 1
    _ds = day_start
    split = {c: sum(1 for t, k in kinds if k == c and t and t >= _ds) for c in ("first_sent",) + FU_COLS}
    print("Sent today (IST) by type: first emails %d, " % split["first_sent"] + ", ".join(f"follow-up {i+1} {split[c]}" for i, c in enumerate(FU_COLS)))
    print(f"First emails sent today per account (limit {FIRST_PER_ACCT}, follow-ups not counted): " + ", ".join(f"{u.split('@')[0][:3]}*** {sum(1 for r in rows if own(r) == u and parse_ts(r.get('first_sent') or '') and parse_ts(r.get('first_sent')) >= day_start)}" for u in sent_by))
    print(f"Queue: {len(queued)} waiting; sent today (IST): {len(today)}; today's cap {cap} per account x {len(accts)} account(s); this hour up to {max(room, 0)}")
    import workday
    if workday.is_weekend():
        print("Weekend (Saturday / Sunday IST): no emails are sent. Search and queueing continue; the queue is sent from Monday.")
        save_log(log, rows); return rows
    if not (lo <= ist_hour < hi) or room <= 0:
        print("Outside send window or at the daily cap: nothing sent this hour")
        save_log(log, rows); return rows
    resume, prof = os.getenv("RESUME_PATH", "resume.pdf"), profile()
    import resume_pick
    picker = resume_pick.Picker(spreadsheet, resume)                 # each role gets its own tailored resume
    pw_of = {a["user"].lower(): a["pw"] for a in accts}
    import threading
    lock = threading.Lock()
    order = [a["user"].lower() for a in accts]
    _last = os.getenv("LAST_SENDER", "yatharthjain2002@gmail.com").strip().lower()      # this mailbox is used last: it only gets new emails once the others have reached their daily first-email limit
    if _last in order: order = [u for u in order if u != _last] + [_last]

    block = max(1, int(os.getenv("ASSIGN_BLOCK", "50")))
    n_assigned = sum(1 for r in rows if r.get("sender"))     # emails already tied to an account (sent, or assigned earlier)

    def assigned(r):
        """A queued (never sent) email goes to the first account, in `order`, that still has room today (hourly room and the first-email limit),
        so the LAST_SENDER mailbox is only used when every other account is full. Emails already sent stay with the account that sent them."""
        nonlocal n_assigned
        cur = (r.get("sender") or "").lower()
        if r.get("first_sent") and cur in order:
            return cur
        for u in order:
            if u in todo and len(todo[u]) < max(left(u), 0) and first_by.get(u, 0) + nfirst.get(u, 0) < FIRST_PER_ACCT:
                r["sender"] = u; n_assigned += 1
                return u
        return ""

    firsts, fups = [], {u: [] for u in order}
    for r in rows:                                       # follow-ups first (they are time-sensitive), always from the account that sent the first email
        nf = next_followup(r)
        if nf: fups.setdefault(own(r), []).append((nf[0], r))
        else:
            ci = next_checkin(r)                          # soft 'no roles now' threads only: day 14 / 30 / 60 from first_sent
            if ci: fups.setdefault(own(r), []).append((f"c{ci}", r))
    todo = {u: list(fups.get(u, [])) for u in order if u in sent_by}
    import reply_core
    meta, style = {}, ""
    if any(t for t in todo.values()):                                  # recipient country + company for the follow-up wording (a plain sheet read, no model)
        meta = reply_core.thread_meta(spreadsheet)
    if any(k[0] == "c" for t in todo.values() for k, _ in t):          # a check-in is due: it also needs the learned style guide
        style = reply_core.load_style(spreadsheet)[0]
    spill, nfirst = [], {}
    for r in queued:                                     # each new email goes to its pre-assigned account
        u = assigned(r)
        if u in todo and len(todo[u]) < max(left(u), 0) and first_by.get(u, 0) + nfirst.get(u, 0) < FIRST_PER_ACCT:
            todo[u].append(("first", r)); nfirst[u] = nfirst.get(u, 0) + 1
        else:
            spill.append(r)
    if os.getenv("ROLE_SPILLOVER", "false").lower() != "false":   # an account that is full / unavailable: its leftovers go to accounts with spare room
        for r in spill:
            cand = [u for u in todo if len(todo[u]) < max(left(u), 0) and first_by.get(u, 0) + nfirst.get(u, 0) < FIRST_PER_ACCT]
            if not cand: break
            _u = max(cand, key=lambda x: left(x) - len(todo[x])); todo[_u].append(("first", r)); nfirst[_u] = nfirst.get(_u, 0) + 1
    import emailverify
    ver = emailverify.Verifier(spreadsheet)                              # first-email addresses are asked of their own mail server (nothing is sent) before anyone is emailed
    print(f"Job address check: {ver.prefetch([r['to'] for t in todo.values() for k, r in t if k == 'first'])} new addresses verified ahead of sending")
    sent_total = [0]
    dead = set()

    def worker(u):
        sv = None
        try:
            sv = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context())
            sv.login(u, pw_of[u])
        except Exception as e:
            print(f"[warn] sending account {u.split('@')[0][:3]}***@{u.split('@')[-1]} cannot log in: {str(e)[:120]}")
            dead.add(u); return                              # its emails stay queued
        try:
            for kind, r in todo[u]:
                with lock:
                    if left(u) <= 0: break
                    if blocked_company(r["to"], r["author"], r["subject"]):
                        r["status"] = "skipped (own employer)"; continue
                    _ok, _why = __import__("emailcheck").check(r["to"])
                    if not _ok and kind == "first":
                        r["status"] = f"skipped (bad address: {_why})"; continue
                    if kind == "first":
                        _g, _gw = ver.gate(r["to"], published=True)           # the recipient's own mail server must not say the mailbox is missing
                        if not _g:
                            if not _gw.startswith("unverified"): r["status"] = f"skipped (bad address: {_gw})"
                            continue
                    if r["to"].lower() in sup:
                        r["status"] = "suppressed"; continue          # never contact an opted-out address again
                    dom = r["to"].split("@")[-1].lower()
                    if MAX_PER_DOMAIN and domains.get(dom, 0) >= MAX_PER_DOMAIN: continue
                if kind == "first":
                    with lock:
                        if first_by.get(u, 0) >= FIRST_PER_ACCT: continue        # today's 40 new emails for this account are done (follow-ups carry on)
                    if picker.should_hold(r.get("post_url", "")):
                        continue                                       # its tailored resume is still being generated: send next hour
                    msg = compose(r["to"], r["subject"], r["body"], picker.path(r.get("post_url", "")), sender=u)
                elif kind[0] == "c":                                  # soft-no check-in: written from the whole thread, in the recipient's country style
                    subj, body = checkin_message(r, int(kind[1]), u, pw_of[u], meta.get(r.get("post_url", ""), ("", ""))[0], prof, style)
                    msg = compose(r["to"], subj, body, reply_to_id=r["message_id"] or None, sender=u)
                else:
                    first = greeting_name(r["author"], r["to"])
                    country, company = meta.get(r.get("post_url", ""), ("", ""))
                    text = globals()["FOLLOWUP_" + kind[1]]
                    body = text.format(first_name=first, at_company=(f" at {company.strip()}" if company and company.strip() else ""), **prof)
                    msg = compose(r["to"], "Re: " + re.sub(r"^(re:\s*)+", "", r["subject"], flags=re.I),
                                  reply_core.follow_style(body, country, first), reply_to_id=r["message_id"] or None, sender=u)
                try:
                    __import__("blocklist").send(sv, msg)
                except (smtplib.SMTPAuthenticationError, smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, OSError) as e:
                    print(f"[warn] sending account {u.split('@')[0][:3]}***@{u.split('@')[-1]} stopped: {str(e)[:120]}")
                    dead.add(u); return
                except Exception as e:
                    with lock: r["status"] = f"failed: {e}"[:200]
                    continue
                with lock:
                    sent_by[u] += 1; hour_by[u] += 1; sent_total[0] += 1
                    if kind == "first":
                        first_by[u] = first_by.get(u, 0) + 1
                        r["sender"] = u
                        r["status"], r["first_sent"], r["message_id"] = "sent", now(), msg["Message-ID"]
                    elif kind[0] == "c":
                        reply_core.after_checkin(r, int(kind[1]))
                    else:
                        n = int(kind[1])
                        r["status"], r[FU_COLS[n - 1]] = f"followup{n} sent", now()
                        r["next_action"] = ""
                    domains[dom] = domains.get(dom, 0) + 1
                    if sent_total[0] % 3 == 0: save_log(log, rows)
                time.sleep(random.uniform(GAP_MIN, GAP_MAX))        # each account paces itself, all accounts run at the same time
        finally:
            try: sv.quit()
            except Exception: pass
    threads = [threading.Thread(target=worker, args=(u,)) for u in todo if todo[u]]
    for t in threads: t.start()
    for t in threads: t.join()
    sent = sent_total[0]
    save_log(log, rows)
    ver.flush(); ver.summary()
    print("Sent today by account: " + ", ".join(f"{u.split('@')[0][:3]}***@{u.split('@')[-1]} {n}" for u, n in sent_by.items()))
    print(f"Hourly send: {sent} emails ({len([r for r in rows if r['status'] == 'queued'])} still queued)")
    STATS["first"] = sent
    return rows


def load_log_rows(log):
    """Reads sent_log. Every row remembers its sheet row number and original values, so a save only touches the rows that changed
    (the daily search and the sender can then run at the same time without overwriting each other)."""
    if log.col_count < len(LOG_HEADER):
        log.add_cols(len(LOG_HEADER) - log.col_count)            # reply_class / reply_at / next_action were added at the end
    vals = log.get_all_values()
    if not vals:
        log.update(range_name="A1", values=[LOG_HEADER]); vals = [LOG_HEADER]
    elif len(vals[0]) < len(LOG_HEADER):
        log.update(range_name="A1", values=[LOG_HEADER]); vals[0] = list(LOG_HEADER)
    rows = []
    for i, v in enumerate(vals[1:], start=2):
        if v and v[0]:
            r = dict(zip(LOG_HEADER, v + [""] * len(LOG_HEADER)))
            r["_row"] = i; r["_orig"] = tuple(r[h] for h in LOG_HEADER)
            rows.append(r)
    return rows


def save_log(log, rows):
    """Writes back only changed rows (in place) and appends new ones; never clears the tab."""
    from gspread.utils import rowcol_to_a1
    n = len(LOG_HEADER)
    upd = [{"range": f"A{r['_row']}:{rowcol_to_a1(r['_row'], n)}", "values": [[r[h] for h in LOG_HEADER]]}
           for r in rows if r.get("_row") and r["_row"] < 10**7 and tuple(r[h] for h in LOG_HEADER) != r["_orig"]]
    for i in range(0, len(upd), 200):
        log.batch_update(upd[i:i + 200])
    new = [r for r in rows if not r.get("_row")]
    if new:
        resp = log.append_rows([[r[h] for h in LOG_HEADER] for r in new], insert_data_option="INSERT_ROWS")
        try:
            start = int(re.search(r"!?[A-Z]+(\d+):", resp["updates"]["updatedRange"]).group(1))
        except Exception:
            start = None
        for k, r in enumerate(new):
            r["_row"] = (start + k) if start else None
            if not start: r["_row"] = 10**7 + k      # unknown position: never rewritten, never appended twice
    for r in rows:
        r["_orig"] = tuple(r[h] for h in LOG_HEADER)


def send_applications(spreadsheet, new_rows, header):
    ix = {h: i for i, h in enumerate(header)}
    try:
        log = spreadsheet.worksheet(LOG_TAB)
    except Exception:
        log = spreadsheet.add_worksheet(LOG_TAB, 2000, len(LOG_HEADER))
    rows = load_log_rows(log)
    import suppression
    sup = suppression.load(spreadsheet)                      # permanent do-not-contact list
    template = open(os.getenv("TEMPLATE", "email_template.txt")).read()
    resume, prof = os.getenv("RESUME_PATH", "resume.pdf"), profile()
    import resume_pick
    picker = resume_pick.Picker(spreadsheet, resume)
    P = "DRY_RUN " if DRY_RUN else ""
    FIRST, F1, F2 = ("DRY_RUN" if DRY_RUN else "sent"), P + "followup1 sent", P + "followup2 sent"
    stats = {"first": 0, "f1": 0, "f2": 0}
    server, sent_n = None, 0

    def connect():
        nonlocal server
        server = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context())
        server.login(os.environ["SMTP_USER"], os.environ["SMTP_APP_PASSWORD"])

    def save():
        save_log(log, rows)

    if not DRY_RUN and not QUEUE:
        connect()

    def deliver(msg):
        nonlocal sent_n
        if DRY_RUN: return "ok"
        try:
            if sent_n and sent_n % BATCH_SIZE == 0:        # end of a batch: checkpoint, rest, fresh connection
                save()
                try: server.quit()
                except Exception: pass
                print(f"Batch of {BATCH_SIZE} sent; resting {BATCH_PAUSE:.0f}s ({sent_n} so far)")
                time.sleep(BATCH_PAUSE)
                connect()
            __import__("blocklist").send(server, msg)
            sent_n += 1
            time.sleep(random.uniform(DELAY_MIN, DELAY_MAX))
            return "ok"
        except Exception as e:
            return f"failed: {e}"[:200]

    try:
        if not DRY_RUN and not QUEUE:
            check_replies(rows, {FIRST, F1})
        # 1) follow-ups. Rows with status 'replied'/'stopped'/anything else are left alone.
        for r in ([] if QUEUE else rows):
            if stats["f1"] + stats["f2"] >= MAX_FOLLOWUPS: break
            age = days_since(r["first_sent"])
            kind = None
            if r["status"] == FIRST and age >= FOLLOWUP1_DAYS: kind, text, key = "f1", FOLLOWUP_1, F1
            elif r["status"] == F1 and age >= FOLLOWUP2_DAYS: kind, text, key = "f2", FOLLOWUP_2, F2
            if not kind: continue
            first = greeting_name(r["author"], r["to"])
            msg = compose(r["to"], "Re: " + re.sub(r"^(re:\s*)+", "", r["subject"], flags=re.I),
                          text.format(first_name=first, **prof), reply_to_id=r["message_id"] or None)
            res = deliver(msg)
            r["status"] = key if res == "ok" else res
            if res == "ok": r[{"f1": "followup1_sent", "f2": "followup2_sent"}[kind]] = now(); stats[kind] += 1
        # 2) going live: send the emails you reviewed during dry run, exactly as stored
        if not DRY_RUN and not QUEUE:
            for r in rows:
                if r["status"] == "DRY_RUN" and stats["first"] < MAX_PER_RUN:
                    msg = compose(r["to"], r["subject"], r["body"], picker.path(r.get("post_url", "")))
                    res = deliver(msg)
                    r["status"] = "sent" if res == "ok" else res
                    if res == "ok": r["first_sent"], r["message_id"] = now(), msg["Message-ID"]; stats["first"] += 1
        # 3) new emails from today's posts
        known = {r["to"].lower() for r in rows}
        for nr in new_rows:
            emails = [e.strip() for e in nr[ix["emails"]].split(",") if e.strip()]
            head = nr[ix["text"]].split("\n")[0]
            from roles import strict_pm_title
            if "|" in head and not strict_pm_title(head):
                continue                      # a post whose role line is not a Product Manager title (analyst, owner, growth manager...): never emailed
            if not emails or len(emails) > MAX_EMAILS_PER_POST or not PM_HEAD.search(nr[ix["text"]][:300]) \
                    or excluded(nr[ix["text"]]):
                continue                      # digest posts / PM not in the headline: never emailed
            if blocked_company(nr[ix["author"]], nr[ix["text"]][:600], *emails):
                continue                      # your own employers: never emailed
            cands = [e for e in emails if not SKIP.search(e) and e.lower() not in sup]
            if not cands or stats["first"] >= MAX_PER_RUN: continue
            to = cands[0]                     # one email per post, to the first address only
            if to.lower() in known: continue
            known.add(to.lower())
            w = ("SKIP", "pharma role") if PHARMA.search(nr[ix["text"]]) else \
                write_first(nr[ix["author"]], template, prof, nr[ix["text"]], to, nr[ix["company"]] if "company" in ix else "",
                                                       nr[ix["country"]] if "country" in ix and len(nr) > ix["country"] else "")
            rec = dict.fromkeys(LOG_HEADER, ""); rec.update(to=to, author=nr[ix["author"]], post_url=nr[ix["post_url"]])
            if w[0] == "SKIP":
                rec.update(status="skipped (not a fit)", body=w[1]); STATS["skipped"] += 1
            elif QUEUE and not DRY_RUN:
                rec.update(status="queued", subject=w[0], body=w[1]); stats["first"] += 1
            else:
                msg = compose(to, w[0], w[1], picker.path(nr[ix["post_url"]]))
                res = deliver(msg)
                rec.update(status=FIRST if res == "ok" else res, first_sent=now(),
                           subject=w[0], body=w[1], message_id=msg["Message-ID"])
                if res == "ok": stats["first"] += 1
            rows.append(rec)
    finally:
        try:
            if server: server.quit()
        except Exception:
            pass
    save()
    STATS.update(first=stats["first"], f1=stats["f1"], f2=stats["f2"])
    print(f"Mailer ({'DRY RUN' if DRY_RUN else 'LIVE'}): {stats['first']} first, {stats['f1']} follow-up 1, {stats['f2']} follow-up 2")
    return rows
