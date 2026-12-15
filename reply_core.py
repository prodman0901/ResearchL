"""Shared reply logic: read replies to OUR outreach, classify them, decide what may be done, write a reply.

Privacy rules (this repo is public, so GitHub Actions logs are world-readable):
  * message bodies, subjects and addresses are NEVER printed; callers print counts only;
  * only mail that matches something we sent (a Message-ID we generated, or a recipient we wrote to) has its body fetched.

Safe by default: nothing here sends mail. replies.py decides, per REPLY_MODE, whether a draft is written or a reply is sent.
"""
import email, imaplib, json, os, re
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.utils import getaddresses, parsedate_to_datetime

# ---------- intents, classes, policy ----------
INTENTS = ["opt_out", "no_roles_now", "ooo_or_later", "auto_reply", "ack", "send_resume_again", "confirm_interest", "asks_question",
           "schedule_call", "offer_or_negotiation", "other"]
# what the follow-up chain cares about
FU_CLASSES = ["opt_out", "no_roles_now", "interested_asks_info", "ooo_or_later", "auto_reply_or_bounce", "other"]
CHECKIN_DAYS = (14, 30, 60)          # soft-no check-ins, counted from first_sent. Exactly these days: country follow-up gaps never shift them.
SENSITIVE_RES = {
    "salary": r"\bsalary\b|\bctc\b|\bcompensation\b|expected (pay|package|salary)|current (pay|package)|\blpa\b|\bpackage\b|\bstipend\b|\bpay ?scale\b|\bremuneration\b",
    "notice_period": r"notice period|\bjoin(ing)? (date|time)|when can you join|how soon can you join|last working day|\blwd\b|serving notice",
    "availability": r"\bavailab(le|ility)\b|\bslot\b|\bcalendar\b|what time|which (day|date)|(call|interview|meeting) (on|at|tomorrow|today)|\bschedule\b|\breschedule\b|\bzoom\b|\bgoogle meet\b|\bteams link\b",
    "offer": r"\boffer\b|\bnegotiat|\bcounter\b|\bhike\b|\bbonus\b|\bequity\b|\besop",
    "background_check": r"background (check|verification)|\bbgv\b|reference check|employment verification",
    "documents": r"\baadhaar\b|\bpan card\b|\bpassport\b|id proof|identity|payslip|salary slip|offer letter|relieving|experience letter|marksheet|certificates?\b|\bdocuments?\b|\bdob\b|date of birth|address proof|bank (details|account)",
    "legal": r"\bnda\b|\bcontract\b|\bagreement\b|legal|non[- ]compete|bond\b|\bnotary",
}
SENSITIVE = {k: re.compile(v, re.I) for k, v in SENSITIVE_RES.items()}
AUTO_OK_DEFAULT = "ack,send_resume_again,confirm_interest"
CONF_MIN = 0.8


def env_int(name, default):
    """Integer from an env var; an unset repo variable arrives as an empty string, which must mean 'use the default'."""
    try:
        return int((os.getenv(name) or "").strip() or default)
    except ValueError:
        return default


def sensitive_tags(text):
    """Defence in depth: tags found in the incoming text itself, independent of what the model says."""
    return sorted(k for k, rx in SENSITIVE.items() if rx.search(text or ""))


NOREPLY_RE = re.compile(r"mailer-daemon|postmaster|no-?reply|do-?not-?reply|donotreply|bounce|notifications?@|automated@|mailer@|\bnoreply\b", re.I)
OOO_SUBJECT_RE = re.compile(r"out of (the )?office|automatic reply|auto[- ]?reply|autoreply|vacation|away from (the )?office|on leave|undeliverable|delivery (status|failure)|returned mail", re.I)
# (a) an explicit request to stop, a complaint, legal wording or hostility: never contact again
OPT_OUT_RE = re.compile(r"unsubscribe|remove (me|my (e-?mail|address|details|name|id))|take me off|delete my (e-?mail|data|details)|stop (e-?mailing|writing|contacting|sending|messaging|spamming)"
                        r"|do not (contact|e-?mail|write|message|call|send)|don'?t (contact|e-?mail|write|message|send)|no more (e-?mails|messages|mails)|never (contact|e-?mail|write)"
                        r"|opt[- ]?out|\bcease\b|\bspam\b|harass|report(ed|ing)? (you|this|your)|legal action|\blawyer|\battorney|\bgdpr\b|data protection|\bcomplain|\bblock(ed|ing)? you"
                        r"|\b(idiot|stupid|scam|scammer|fraud|shut up|f+u+c+k|bastard)\b|leave me alone|how did you get my", re.I)
# (b) a polite 'no': no openings, not hiring, not a fit right now, filled, 'we will keep your CV'
SOFT_NO_RE = re.compile(r"\bno (current |open |suitable |relevant |such )?(openings?|vacanc(y|ies)|roles?|positions?|requirements?)\b|not (currently |actively )?(hiring|recruiting)|hiring freeze|on hold"
                        r"|(position|role|vacancy|job) (has been |is |was |is now )?(filled|closed|on hold|no longer (open|available))|filled (the |this )?(role|position)"
                        r"|not (a |the )?(good |right |best )?fit|not (a )?match|(keep|retain|hold|save) (your|the) (cv|resume|profile|details)|(keep|hold|have) (you|it) (in mind|on file)|on file"
                        r"|no longer (hiring|looking|recruiting)|(decided|going) to (move forward|proceed) with (another|other|someone)|not (moving|proceeding) forward|nothing (suitable|available|open)"
                        r"|(will|shall) (reach|get back|contact) (out )?(to you )?(if|when|once)|if (anything|something|a role|any role) (comes|opens|matches)", re.I)
# ambiguous 'no' (could mean 'not you' or 'stop writing'): treated as stop + needs you
WEAK_NO_RE = re.compile(r"not interested|no,? thanks?|no thank you|not looking|\brefrain\b|please (do not|don'?t)\b|^\s*no\s*[.!]?\s*$", re.I | re.M)


def is_automated(headers, from_addr="", subject=""):
    """True for bounces, bulk/list mail and robot replies. `headers` is a dict with lower-case keys."""
    h = {k.lower(): (v or "") for k, v in headers.items()}
    if NOREPLY_RE.search(from_addr or ""):
        return True
    if h.get("auto-submitted", "no").strip().lower() not in ("", "no"):
        return True
    if re.search(r"bulk|junk|list|auto_reply", h.get("precedence", ""), re.I) or h.get("list-unsubscribe") or h.get("x-autoreply") or h.get("x-autorespond"):
        return True
    if "x-auto-response-suppress" in h and OOO_SUBJECT_RE.search(subject or ""):
        return True
    return False


def looks_like_ooo(subject, text):
    return bool(OOO_SUBJECT_RE.search(subject or "")) or bool(re.search(r"out of (the )?office|on leave|will (be back|return)|currently away|limited access to (my )?email", (text or "")[:600], re.I))


def heuristic_classify(text, subject="", automated=False):
    """Keyword fallback / safety net. Deliberately cautious: unknown -> 'other' with low confidence; an unclear 'no' counts as a stop."""
    t = f"{subject}\n{text}"[:3000]
    tags = sensitive_tags(t)
    base = {"return_date": "", "sensitive": tags, "ambiguous": False}
    if automated or looks_like_ooo(subject, text):
        rd = parse_return_date(t)
        intent = "ooo_or_later" if (looks_like_ooo(subject, text) or rd) else "auto_reply"      # a robot reply that names a date is an out-of-office
        return dict(base, intent=intent, confidence=0.9, return_date=rd, summary="automatic reply")
    body = text or ""
    if OPT_OUT_RE.search(t) or re.match(r"\s*stop\b", body, re.I):
        return dict(base, intent="opt_out", confidence=0.9, summary="asked to stop")
    if SOFT_NO_RE.search(t):
        return dict(base, intent="no_roles_now", confidence=0.8, summary="no openings right now")
    if WEAK_NO_RE.search(body[:600]):
        return dict(base, intent="opt_out", confidence=0.7, ambiguous=True, summary="unclear no")      # a bare 'no' is stopped and flagged 'needs you' without asking the model
    if re.search(r"(reach|contact|get back|revert|connect|follow up) (to you |with you |back )?(in|after|on|next|later)|\bnext (week|month|quarter)\b|after (diwali|the holidays|new year)|\blater\b", t, re.I):
        return dict(base, intent="ooo_or_later", confidence=0.7, return_date=parse_return_date(t), summary="asked to come back later")
    if re.search(r"(share|send|re-?send|attach|forward) (me )?(your |the |an? )?(updated )?(resume|cv)|resume (please|attached)|can you (share|send) your (resume|cv)", t, re.I):
        return dict(base, intent="send_resume_again", confidence=0.8, summary="asks for the resume")
    if re.search(r"still interested|are you (still )?(looking|interested)|confirm (your )?interest", t, re.I):
        return dict(base, intent="confirm_interest", confidence=0.8, summary="asks if still interested")
    if re.search(r"^\s*(thanks|thank you|received|noted|got it|acknowledg)", body, re.I) and len(body.split()) < 40:
        return dict(base, intent="ack", confidence=0.8, summary="acknowledgement")
    return dict(base, intent="other", confidence=0.5, summary="needs reading")


def fu_class(intent):
    """Follow-up chain class for a message intent."""
    return {"opt_out": "opt_out", "no_roles_now": "no_roles_now", "ooo_or_later": "ooo_or_later", "auto_reply": "auto_reply_or_bounce"}.get(
        intent, "other" if intent == "other" else "interested_asks_info")


_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def parse_return_date(text, today=None):
    """YYYY-MM-DD of a return/'get back' date mentioned in the text, else ''. Understands 'on 5 Jan', 'January 5', '2027-01-05', '05/01/2027'."""
    today = today or datetime.now(timezone.utc).date()
    t = (text or "")[:1500]
    found = []
    for m in re.finditer(r"\b(20\d\d)-(\d\d)-(\d\d)\b", t):
        found.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    for m in re.finditer(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d\d)\b", t):
        found.append((int(m.group(3)), int(m.group(2)), int(m.group(1))))
    for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:,?\s+(20\d\d))?", t, re.I):
        found.append((int(m.group(3) or 0), _MONTHS[m.group(2).lower()[:3]], int(m.group(1))))
    for m in re.finditer(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?!\d)(?:st|nd|rd|th)?(?:,?\s+(20\d\d))?", t, re.I):
        found.append((int(m.group(3) or 0), _MONTHS[m.group(1).lower()[:3]], int(m.group(2))))
    best = None
    for y, mo, d in found:
        try:
            dt = datetime(y or today.year, mo, d).date()
            if not y and dt < today:
                dt = datetime(today.year + 1, mo, d).date()
        except ValueError:
            continue
        if today <= dt <= today + timedelta(days=180):
            best = dt if best is None or dt > best else best      # the latest date mentioned is the return date
    return best.isoformat() if best else ""


def postpone_date(return_date, today=None, default_days=14):
    today = today or datetime.now(timezone.utc).date()
    try:
        d = datetime.strptime(return_date, "%Y-%m-%d").date()
        if today < d <= today + timedelta(days=180):
            return (d + timedelta(days=1)).isoformat()            # the day after they are back
    except (TypeError, ValueError):
        pass
    return (today + timedelta(days=default_days)).isoformat()


# ---------- soft-no check-ins: day 14, 30, 60 from first_sent (and then stop) ----------
STAMP = "%Y-%m-%d %H:%M"


def _ts(s):
    try:
        return datetime.strptime((s or "")[:16], STAMP).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def age_days(first_sent, now=None):
    t = _ts(first_sent)
    return ((now or datetime.now(timezone.utc)).date() - t.date()).days if t else -1


def checkin_state(first_sent, now=None):
    """next_action for a thread that just said 'no roles now': the next check-in day still ahead of us ('checkin:N'), or 'done' after day 60."""
    age = age_days(first_sent, now)
    for n, d in enumerate(CHECKIN_DAYS, start=1):
        if d > age:
            return f"checkin:{n}"
    return "done"


def checkin_due(r, now=None):
    """n (1..3) when this soft-no thread is due its n-th check-in, else None."""
    if r.get("status") != "no_roles_now":
        return None
    m = re.fullmatch(r"checkin:([123])", (r.get("next_action") or "").strip())
    if not m:
        return None
    n = int(m.group(1))
    return n if age_days(r.get("first_sent", ""), now) >= CHECKIN_DAYS[n - 1] else None


def after_checkin(r, n, now=None):
    """Book-keeping after check-in n went out."""
    stamp = (now or datetime.now(timezone.utc)).strftime(STAMP)
    r["checkin_log"] = (((r.get("checkin_log") or "") + ";") if r.get("checkin_log") else "") + f"{n}:{stamp}"
    r["next_action"] = f"checkin:{n + 1}" if n < len(CHECKIN_DAYS) else "done"


def checkin_stamps(r):
    """Timestamps of the check-ins already sent (they count toward the daily caps like any other email)."""
    return [x.split(":", 1)[1] for x in (r.get("checkin_log") or "").split(";") if ":" in x]


# ---------- the policy table (pure, unit-tested) ----------
def decide(c, mode="draft", auto_classes=AUTO_OK_DEFAULT, automated=False):
    """c = {intent, confidence, sensitive[], ambiguous}. Returns (action, reason). Actions:
         ignore        nothing to do (robot mail)               stop_forever  never write again + suppression list (opt-out, or unclear 'no')
         checkin       polite 'no roles now': slow check-ins    postpone      wait, then follow up as planned
         escalate      needs the user; a holding draft may be written, never auto-sent
         draft         reply is written for review              auto          reply may be sent now (live mode, allow-listed class, confident, no sensitive topic)"""
    intent, conf, tags = c.get("intent", "other"), float(c.get("confidence") or 0), list(c.get("sensitive") or [])
    if automated or intent == "auto_reply":
        return "ignore", "automatic mail"
    if intent == "opt_out":
        return "stop_forever", "ambiguous: needs you" if c.get("ambiguous") else "opt-out"
    if intent == "no_roles_now":
        return "checkin", "no roles now"
    if intent == "ooo_or_later":
        return "postpone", "out of office / later"
    if tags:
        return "escalate", "sensitive: " + ",".join(tags)
    if intent in ("offer_or_negotiation", "schedule_call", "asks_question", "other"):
        return "escalate", f"{intent} needs you"
    if conf < CONF_MIN:
        return "escalate", f"low confidence {conf:.2f}"
    allowed = {x.strip() for x in (auto_classes or "").split(",") if x.strip()}
    if mode == "live" and intent in allowed:
        return "auto", intent
    return "draft", intent if mode != "live" else f"{intent} not in REPLY_AUTO_CLASSES"


# ---------- model ----------
def _chat(system, user, model=None, temperature=0):
    from openai import OpenAI
    r = OpenAI(api_key=os.environ["OPENAI_API_KEY"]).chat.completions.create(
        model=model or os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=temperature, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return json.loads(r.choices[0].message.content)


CLASSIFY_SYS = """You classify ONE email that someone sent in reply to a job application or business outreach email from a candidate.
Return JSON {"intent": one of %s, "confidence": 0-1, "opt_out_risk": 0-1, "return_date": "YYYY-MM-DD or empty", "summary": "one neutral line, max 15 words, no names or contact details"}.
intent meanings:
 opt_out = an explicit request to stop, unsubscribe, remove them or 'do not contact', legal or complaint wording, or a hostile/abusive reply.
 no_roles_now = a polite no: no openings, not hiring, not a fit right now, position filled, 'we will keep your CV'. They have NOT asked us to stop writing.
 ooo_or_later = out of office, or 'contact me after X'.   auto_reply = robot acknowledgement or bounce.
 ack = just thanks or confirms receipt.   send_resume_again = asks for the resume/CV/profile again.   confirm_interest = asks whether the candidate is still interested.
 asks_question = asks something that needs facts.   schedule_call = proposes or asks for a call/interview time.   offer_or_negotiation = offer, pay, terms.
 other = anything else or unclear.
opt_out_risk = how likely the sender would be annoyed by a later polite check-in (0 = clearly fine, 1 = wants to be left alone). If a 'no' could mean either 'not you'
or 'stop writing', say opt_out with low confidence. return_date only if a date is stated or clearly implied (today is %s).
Be conservative: if unsure use other with low confidence.""" % (INTENTS, "{today}")


def classify(text, subject="", automated=False, ask=None):
    """Model classification, always combined with the keyword safety net (an explicit opt-out phrase always wins; an unclear 'no' becomes a stop)."""
    h = heuristic_classify(text, subject, automated)
    tags = set(h["sensitive"])
    if h["intent"] != "other" and h["confidence"] >= 0.7:
        return h                              # the cheap rules placed it (robot headers, out-of-office, stop/unsubscribe, 'no openings', thanks, resume request): no model call
    if not (os.getenv("OPENAI_API_KEY") or ask):
        return h
    try:
        sysmsg = CLASSIFY_SYS.replace("{today}", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        d = (ask or _chat)(sysmsg, f"SUBJECT: {subject[:200]}\nAUTOMATED_HEADERS: {automated}\n\nBODY:\n{(text or '')[:2500]}")
        intent = d.get("intent") if d.get("intent") in INTENTS else "other"
        conf, risk = float(d.get("confidence") or 0.5), float(d.get("opt_out_risk") or 0)
        rd = d.get("return_date") or ""
        rd = rd if re.fullmatch(r"20\d\d-\d\d-\d\d", rd) else parse_return_date(text)
        amb = False
        if automated and intent not in ("ooo_or_later", "auto_reply"):
            intent = "auto_reply"
        elif h["intent"] == "opt_out" and not h["ambiguous"]:
            intent = "opt_out"                                              # an explicit phrase beats the model
        elif intent == "opt_out":
            amb = conf < 0.8
        elif intent == "no_roles_now" and (risk >= 0.3 or conf < 0.75 or h["ambiguous"]):
            intent, amb = "opt_out", True                                    # could be 'stop' as well: stop, and ask the user
        elif intent in ("other", "asks_question") and h["intent"] == "opt_out" and h["ambiguous"]:
            intent, amb = "opt_out", True
        return {"intent": intent, "confidence": conf, "return_date": rd, "ambiguous": amb,
                "summary": re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d\s-]{8,}", "", str(d.get("summary") or ""))[:140], "sensitive": sorted(tags)}
    except Exception as e:                      # never print the error text: it can echo the message
        print(f"[warn] classify fell back to keywords ({type(e).__name__})")
        return h


# ---------- IMAP ----------
def _dec(v):
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return v or ""


def _body_text(msg):
    parts = [msg] if not msg.is_multipart() else list(msg.walk())
    for p in parts:
        if p.get_content_type() == "text/plain" and "attachment" not in str(p.get("Content-Disposition", "")):
            try:
                raw = p.get_payload(decode=True) or b""
                txt = raw.decode(p.get_content_charset() or "utf-8", "ignore")
                return strip_quotes(txt)
            except Exception:
                continue
    for p in parts:
        if p.get_content_type() == "text/html":
            raw = (p.get_payload(decode=True) or b"").decode(p.get_content_charset() or "utf-8", "ignore")
            return strip_quotes(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)))
    return ""


def strip_quotes(t):
    out = []
    for ln in (t or "").replace("\r", "").split("\n"):
        if re.match(r"\s*(on .{5,80}wrote:|-{2,}\s*original message|from: .*@|_{5,})", ln, re.I) or ln.lstrip().startswith(">"):
            if ln.lstrip().startswith(">"):
                continue
            break
        out.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()[:4000]


def parse_message(raw):
    m = email.message_from_bytes(raw)
    try:
        dt = parsedate_to_datetime(m.get("Date"))
        dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        dt = datetime.now(timezone.utc)
    frm = (getaddresses([m.get("From", "")]) or [("", "")])[0][1].lower()
    headers = {k.lower(): _dec(v) for k, v in m.items()}
    return {"from": frm, "subject": _dec(m.get("Subject")), "date": dt, "message_id": (m.get("Message-ID") or "").strip(),
            "in_reply_to": (m.get("In-Reply-To") or "").strip(), "references": (m.get("References") or "").strip(),
            "headers": headers, "text": _body_text(m)}


def connect(user, pw):
    m = imaplib.IMAP4_SSL("imap.gmail.com")
    m.login(user, pw)
    m.select("INBOX", readonly=True)             # read-only: nothing is marked as read or changed
    return m


def messages_from(m, address, since_date):
    """Parsed messages in INBOX from exactly `address` on/after since_date (datetime). Bodies are fetched with PEEK."""
    d = since_date.strftime("%d-%b-%Y")
    typ, data = m.search(None, f'(FROM "{address}" SINCE {d})')
    out = []
    for num in (data[0].split()[-10:] if typ == "OK" and data and data[0] else []):
        t, msg = m.fetch(num, "(BODY.PEEK[])")
        if t == "OK" and msg and msg[0]:
            p = parse_message(msg[0][1])
            if p["from"] == address.lower():
                out.append(p)
    return out


# ---------- the whole thread: what we sent (original, follow-ups, replies) and everything they wrote ----------
def sent_mailbox(m):
    typ, boxes = m.list()
    for b in boxes or []:
        line = b.decode("utf-8", "ignore")
        if "\\Sent" in line:
            q = re.findall(r'"([^"]*)"', line)
            return q[-1] if q else line.split()[-1]
    return "[Gmail]/Sent Mail"


def messages_to(user, pw, address, since_date, limit=12):
    """Mail WE sent to `address` since since_date (original email, follow-ups, our replies), read-only, from the Sent folder."""
    m = imaplib.IMAP4_SSL("imap.gmail.com")
    try:
        m.login(user, pw)
        m.select(f'"{sent_mailbox(m)}"', readonly=True)
        typ, data = m.search(None, f'(TO "{address}" SINCE {since_date.strftime("%d-%b-%Y")})')
        out = []
        for num in (data[0].split()[-limit:] if typ == "OK" and data and data[0] else []):
            t, d = m.fetch(num, "(BODY.PEEK[])")
            if t == "OK" and d and d[0]:
                out.append(parse_message(d[0][1]))
        return out
    finally:
        try: m.logout()
        except Exception: pass


def fetch_thread(user, pw, address, since_date):
    """[{'who': 'us'|'them', 'date', 'subject', 'text'}] oldest first. Bodies are for the writer's prompt only: never printed."""
    out = []
    try:
        m = connect(user, pw)
        try:
            out += [{"who": "them", "date": x["date"], "subject": x["subject"], "text": x["text"]} for x in messages_from(m, address, since_date)]
        finally:
            try: m.logout()
            except Exception: pass
    except Exception as e:
        print(f"[warn] thread read (inbox) failed ({type(e).__name__})")
    try:
        out += [{"who": "us", "date": x["date"], "subject": x["subject"], "text": x["text"]} for x in messages_to(user, pw, address, since_date)]
    except Exception as e:
        print(f"[warn] thread read (sent) failed ({type(e).__name__})")
    return sorted(out, key=lambda z: z["date"])


def thread_text(thread, orig_subject="", orig_body="", per_msg=900, limit=7000):
    """The conversation as text for the writer. The stored original email is always first; sent copies of it are not repeated."""
    lines = []
    ob = re.sub(r"\s+", " ", orig_body or "")[:60]
    if orig_body or orig_subject:
        lines.append(f"[YOU, original email] Subject: {orig_subject}\n{(orig_body or '')[:per_msg]}")
    for x in thread or []:
        if x["who"] == "us" and ob and re.sub(r"\s+", " ", x["text"])[:60] == ob:
            continue
        who = "YOU" if x["who"] == "us" else "THEM"
        when = x["date"].strftime("%Y-%m-%d") if hasattr(x["date"], "strftime") else str(x["date"])[:10]
        lines.append(f"[{who}, {when}] {x['text'][:per_msg]}")
    txt = "\n\n".join(lines)
    return txt if len(txt) <= limit else txt[:limit // 2] + "\n[...]\n" + txt[-limit // 2:]


def country_map(spreadsheet):
    """{post_url: country} from the main sheet (two columns only), used to find the recipient's country for a sent_log row."""
    try:
        ws = spreadsheet.sheet1
        head = ws.row_values(1)
        pu, co = head.index("post_url"), head.index("country")
        urls, cs = ws.col_values(pu + 1), ws.col_values(co + 1)
        cs += [""] * (len(urls) - len(cs))
        return {u: c for u, c in zip(urls[1:], cs[1:]) if u}
    except Exception as e:
        print(f"[warn] country lookup unavailable ({type(e).__name__}); default tone is used")
        return {}


# ---------- country: greeting, closing, spelling, prompt block (country_profiles.py) ----------
GREETING = {"india": "Hello", "us": "Hi", "canada": "Hi", "uk": "Hello", "ireland": "Hello", "dach": "Dear", "netherlands": "Hi", "france": "Dear",
            "nordics": "Hi", "gulf": "Dear", "singapore": "Dear", "anz": "Hi", "japan": "Dear"}
CLOSING = {"india": "Best regards,", "us": "Best,", "canada": "Kind regards,", "uk": "Kind regards,", "ireland": "Kind regards,", "dach": "Kind regards,",
           "netherlands": "Kind regards,", "france": "Kind regards,", "nordics": "Best regards,", "gulf": "Best regards,", "singapore": "Best regards,",
           "anz": "Kind regards,", "japan": "Best regards,"}
PROTECT = ("Lokal", "Spyne.AI", "Spyne", "Melooha", "Anaflux", "Diylar", "Diyler", "Sahi English", "Kundli", "Dasha", "AstroLokal", "Astrodial")


def _region(country):
    try:
        import country_profiles as cp
        return cp.profile_for(country)["region"]
    except Exception:
        return "india"


def greeting_for(country, first_name):
    g = GREETING.get(_region(country), "Hello")
    return f"{g} {first_name}," if first_name else ("Dear Sir or Madam," if g == "Dear" else "Hello,")


def closing_for(country):
    return CLOSING.get(_region(country), "Best regards,")


def tone_block(country):
    try:
        import country_profiles as cp
        return cp.email_prompt_block(country)
    except Exception:
        return ""


def spell(text, country):
    """Spelling of the recipient's market (UK/US) for fixed wording and model output. Proper nouns and acronyms are protected."""
    try:
        import country_profiles as cp
        return cp.apply_spelling(text, cp.profile_for(country)["spelling"], protect=PROTECT)
    except Exception:
        return text


def known_country(country):
    """True only for a country country_profiles recognises (not '', 'Remote' or an unknown place)."""
    try:
        import country_profiles as cp
        key = re.sub(r"\s+", " ", (country or "").strip().lower())
        return key in cp._COUNTRY_TO_REGION
    except Exception:
        return False


def follow_style(text, country, first_name=""):
    """Greeting / closing / spelling of the recipient's market for a TEMPLATE follow-up (no model). A country we do not recognise leaves the text exactly as written."""
    if not known_country(country):
        return text
    name = "" if (first_name or "").strip().lower() in ("", "there", "team", "hiring team") else first_name
    text = re.sub(r"^(?:Hi|Hello|Dear) [^,\n]{1,40},", greeting_for(country, name), text, count=1)
    text = re.sub(r"\n(?:Thanks|Thank you|Regards|Best regards|Kind regards|Best|Sincerely),\n", f"\n{closing_for(country)}\n", text, count=1)
    return spell(text, country)


def thread_meta(spreadsheet):
    """{post_url: (country, company)} from the main sheet (three columns only): the recipient's market and company for a sent_log row."""
    try:
        ws = spreadsheet.sheet1
        head = ws.row_values(1)
        cols = [ws.col_values(head.index(h) + 1) if h in head else [] for h in ("post_url", "country", "company")]
        n = len(cols[0])
        co, cm = (cols[1] + [""] * n)[:n], (cols[2] + [""] * n)[:n]
        return {u: (c, m) for u, c, m in zip(cols[0][1:], co[1:], cm[1:]) if u}
    except Exception as e:
        print(f"[warn] country/company lookup unavailable ({type(e).__name__}); follow-ups keep their plain wording")
        return {}


def localize(body, country):
    """Country greeting / closing / spelling for an already written first email (a leading 'Hi X,' and a closing 'Thanks,' are swapped)."""
    body = re.sub(r"^(?:Hi|Hello|Dear) ([^,\n]{1,40}),", lambda m: greeting_for(country, m.group(1)), body, count=1)
    body = re.sub(r"\n(?:Thanks|Thank you|Regards|Best regards|Kind regards|Best|Sincerely),\n", f"\n{closing_for(country)}\n", body, count=1)
    return spell(body, country)


def load_style(sp):
    """(style guide text, facts he stated in past replies) from the private reply_profile tab; ('', '') if it does not exist yet."""
    try:
        rows = sp.worksheet("reply_profile").get_all_values()[1:]
    except Exception:
        return "", ""
    return ("\n".join(f"{r[1]}: {r[2]}" for r in rows if len(r) > 2 and r[1] != "stated_facts"),
            "\n".join(r[2] for r in rows if len(r) > 2 and r[1] == "stated_facts"))


# ---------- follow-up triage (used by mailer.send_due and dev_send) ----------
TRIAGE_STATES = {"followup2 sent", "followup3 sent", "followup4 sent", "followup5 sent", "followup6 sent", "no_roles_now"}      # after the day-3 follow-up, and soft-no threads awaiting a check-in


def apply_reply_to_row(r, c, now):
    """Update a follow-up row from a classified reply (shared by triage_rows and replies.py). Returns the row's new class."""
    cls = fu_class(c["intent"])
    stamp = now.strftime(STAMP)
    r["reply_class"], r["reply_at"] = cls, stamp
    soft = r.get("status") == "no_roles_now"
    if cls == "opt_out":
        r["status"], r["next_action"] = "opted_out", "stop_forever" + (" (needs you)" if c.get("ambiguous") else "")
        r["_suppress"] = True
    elif cls == "no_roles_now":
        r["status"], r["next_action"] = "no_roles_now", checkin_state(r.get("first_sent", ""), now)
    elif cls == "ooo_or_later":
        if not soft:
            r["next_action"] = "postpone:" + postpone_date(c.get("return_date"), now.date())
    elif cls == "auto_reply_or_bounce":
        if not soft:
            r["next_action"] = ""                # a robot acknowledgement: carry on with the follow-ups
    else:
        r["status"], r["next_action"] = "replied", "engine"          # a person wrote: replies.py takes the thread
    return cls


def triage_rows(rows, addr_of, due_fn, creds_of, ask=None, now=None):
    """Before a follow-up or check-in goes out, read the recipient's reply (if any), classify it and set the row accordingly.
    rows: dicts with status, first_sent, sender, reply_class, reply_at, next_action.  Returns the number of rows looked at.
    Rows that were looked at get row['_triaged']=True so the old blind 'any mail = replied' check skips them. A row that must be put on the
    permanent do-not-contact list gets row['_suppress']=True (the caller writes the sheet tab). With no reply the row is left exactly as it was."""
    if not (os.getenv("OPENAI_API_KEY") or ask):
        return 0                                  # no model: keep the old behaviour
    now = now or datetime.now(timezone.utc)
    work = [r for r in rows if r.get("status") in TRIAGE_STATES and due_fn(r)]
    by_box = {}
    for r in work:
        by_box.setdefault(creds_of(r)[0], []).append(r)
    looked = 0
    for user, rs in by_box.items():
        try:
            pw = creds_of(rs[0])[1]
            m = connect(user, pw)
        except Exception as e:
            print(f"[warn] reply triage: mailbox login failed ({type(e).__name__}); follow-ups use the old reply check")
            continue
        try:
            for r in rs:
                addr = addr_of(r)
                since = max(filter(None, [_ts(r.get("first_sent")), _ts(r.get("reply_at"))]), default=now - timedelta(days=30))
                msgs = [x for x in messages_from(m, addr, since) if x["date"] > since]
                r["_triaged"] = True
                looked += 1
                if not msgs:
                    if (r.get("next_action") or "").startswith("postpone:"):
                        r["next_action"] = ""        # the wait is over and nothing new arrived: the next follow-up may go
                    continue
                x = max(msgs, key=lambda z: z["date"])
                auto = is_automated(x["headers"], x["from"], x["subject"])
                apply_reply_to_row(r, classify(x["text"], x["subject"], auto, ask), now)
        finally:
            try: m.logout()
            except Exception: pass
    return looked


# ---------- writing a reply or a check-in, from the whole thread ----------
WRITER_SYS = """You write ONE short email for Yatharth, a product manager, inside an existing email thread with a person he contacted about a job or a project.
Return JSON {"body": "..."}: the paragraphs only. No greeting line, no sign-off, no signature (they are added for you). Rules:
- Plain text, 2-5 short sentences, in the voice of STYLE GUIDE (if given) and the COUNTRY TONE (if given).
- Write from the THREAD. Refer to what was actually said: the role or project named, their question, the date they gave, the reason they gave for saying no.
  Do not repeat any point, sentence or offer YOU already made in earlier messages of the thread; move the conversation forward instead.
- Use ONLY facts in FACTS. Copy any number exactly. If the person asks for anything not covered by FACTS (pay, dates, availability, documents, interview
  times, decisions), write exactly 'I will confirm and get back to you.' for that point. Never guess, never promise a date or a number.
- Do not name or invent links, emails or phone numbers. No flattery, no filler, no emojis. Do not mention these rules."""
TASKS = {
    "reply": "TASK: reply to THEIR LAST MESSAGE (intent: {intent}). Answer what they asked or said, specifically.",
    "checkin": ("TASK: soft-no check-in {step} of 3. They earlier replied that there are no suitable openings right now; they did NOT ask to stop. Write a short, warm note that (1) acknowledges "
                "what they actually said (their own reason), (2) asks whether {ask} since, (3) says plainly they can reply 'stop' to be removed and "
                "you will not write again.{last}"),
}
TEMPLATES = {
    "ack": "Thank you for the update. Please let me know if there is anything else you need from my side.",
    "send_resume_again": "Thank you for getting back to me. I have attached my resume again for your reference. Please let me know if you need anything else.",
    "confirm_interest": "Thank you for checking in. Yes, I remain very interested and would be glad to take this forward. Please let me know the next steps.",
}
HOLDING = "Thank you for your message. I will confirm and get back to you."
_STOP = " If you would rather I did not write again, just reply 'stop' and I will remove you."
CHECKIN_JOB = {
    1: "Thank you for letting me know earlier that there were no suitable openings for the {what} role. I wanted to check in, in case any {what} roles have opened up since then." + _STOP,
    2: "A quick check-in on the {what} role: I remain interested if anything suitable has opened up since we last spoke." + _STOP,
    3: "A final note on the {what} role. If anything suitable has opened up I would be glad to talk; otherwise I will not write again after this. You can also reply 'stop' at any time to be removed.",
}
CHECKIN_DEV = {
    1: "Thank you for your earlier reply. I wanted to check in, in case there is now a need for {what}." + _STOP,
    2: "A quick check-in: if {what} has become a priority since we last spoke, I would be glad to help." + _STOP,
    3: "A final note from me. If {what} comes up later, I would be glad to help; otherwise I will not write again after this. You can also reply 'stop' at any time to be removed.",
}
_GENERIC = set("""thank thanks please would could there their about regarding kindly hello regards again which where while these those other since still
with from that this have been were will your yours email message great looking forward position role roles application applied sorry unfortunately""".split())


def role_from_subject(subject, default="Product Manager"):
    s = re.sub(r"^(re:\s*)+", "", subject or "", flags=re.I)
    s = re.sub(r"^application:\s*", "", s, flags=re.I)
    s = s.split("|")[0].strip()
    return s if 3 <= len(s) <= 60 and "yatharth" not in s.lower() else default


def numbers_in(t):
    return set(re.findall(r"\d+(?:\.\d+)?", t or ""))


def _distinct(t):
    return {w for w in re.findall(r"[a-z]{5,}", (t or "").lower())} - _GENERIC


def _grams(t, n=7):
    w = re.findall(r"[a-z0-9']+", (t or "").lower())
    return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def write_reply(intent, incoming_text, first_name, signoff, facts, style="", ask=None, *, thread=None, orig=("", ""), country="",
                kind="reply", step=0, what="", dev=False, model=True):
    """(body, used_model). kind='reply' answers their last message; kind='checkin' is a soft-no check-in (step 1..3).
    Greeting, closing and spelling follow the recipient's country; `signoff` is the closing + identity block appended after the body.
    The model's text is discarded for a fixed template if it quotes a number we do not have, touches pay/dates/documents, invents a link,
    repeats an earlier message of ours, or does not refer to anything in the thread."""
    greet = greeting_for(country, first_name)
    if kind == "checkin":
        fb_mid = (CHECKIN_DEV if dev else CHECKIN_JOB)[step].format(what=what)
    else:
        fb_mid = TEMPLATES.get(intent, HOLDING)
    fallback = spell(f"{greet}\n\n{fb_mid}\n\n{signoff}", country)
    if not model or not (os.getenv("OPENAI_API_KEY") or ask):
        return fallback, False
    try:
        thread = thread() if callable(thread) else thread        # the conversation is read lazily: only when a model draft is actually needed
        tt = thread_text(thread, *orig)
        ask_what = (f"{what or 'the work you discussed'} has become a need" if dev else f"any suitable {what or 'product'} role (or a similar one) has opened up")
        task = TASKS["checkin"].format(step=step, ask=ask_what, last=" This is the last note: say you will not write again." if step == 3 else "") if kind == "checkin" \
            else TASKS["reply"].format(intent=intent)
        user = (f"{task}\n\nFIRST NAME: {first_name or '(unknown)'}\n\n{tone_block(country)}\n\nFACTS:\n{facts[:6000]}\n\nSTYLE GUIDE:\n{style[:2500] or '(none)'}\n\n"
                f"THREAD (oldest first; YOU = Yatharth):\n{tt}\n\nTHEIR LAST MESSAGE:\n{(incoming_text or '')[:2000]}")
        mid = (ask or _chat)(WRITER_SYS, user, temperature=0.3).get("body", "").strip()
        mid = mid.replace(signoff.strip(), "").strip()
        theirs = " ".join(x["text"] for x in (thread or []) if x["who"] == "them") + " " + (incoming_text or "")
        ours = [x["text"] for x in (thread or []) if x["who"] == "us"] + [orig[1] or ""]
        cited = _distinct(theirs) | _distinct(orig[0]) | _distinct(orig[1])
        bad = (not mid or len(mid) > 1200
               or (numbers_in(mid) - numbers_in(facts) - numbers_in(signoff) - numbers_in(theirs))
               or sensitive_tags(mid) or re.search(r"https?://|www\.|[\w.+-]+@[\w-]+\.\w+", mid)
               or not (_distinct(mid) & cited)
               or any(_grams(mid) & _grams(o) for o in ours if o))
        if bad:
            return fallback, False          # invented number, pay/dates/documents, an invented link, a repeat of our own words, or nothing from the thread
        if kind == "checkin" and not re.search(r"reply ['\"]?stop", mid, re.I):
            mid += _STOP
        return spell(f"{greet}\n\n{mid}\n\n{signoff}", country), True
    except Exception as e:
        print(f"[warn] reply writer fell back to a template ({type(e).__name__})")
        return fallback, False
