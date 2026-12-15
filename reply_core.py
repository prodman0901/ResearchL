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
INTENTS = ["not_interested", "ooo_or_later", "auto_reply", "ack", "send_resume_again", "confirm_interest", "asks_question",
           "schedule_call", "offer_or_negotiation", "other"]
# what the follow-up chain cares about
FU_CLASSES = ["interested_asks_info", "ooo_or_later", "not_interested", "auto_reply_or_bounce", "other"]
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


def env_int(name, default):
    """Integer from an env var; an unset repo variable arrives as an empty string, which must mean 'use the default'."""
    try:
        return int((os.getenv(name) or "").strip() or default)
    except ValueError:
        return default
CONF_MIN = 0.8


def sensitive_tags(text):
    """Defence in depth: tags found in the incoming text itself, independent of what the model says."""
    return sorted(k for k, rx in SENSITIVE.items() if rx.search(text or ""))


NOREPLY_RE = re.compile(r"mailer-daemon|postmaster|no-?reply|do-?not-?reply|donotreply|bounce|notifications?@|automated@|mailer@|\bnoreply\b", re.I)
OOO_SUBJECT_RE = re.compile(r"out of (the )?office|automatic reply|auto[- ]?reply|autoreply|vacation|away from (the )?office|on leave|undeliverable|delivery (status|failure)|returned mail", re.I)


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
    """Keyword fallback used when no model is available. Deliberately cautious: unknown -> 'other' with low confidence."""
    t = f"{subject}\n{text}"[:3000]
    tags = sensitive_tags(t)
    if automated or looks_like_ooo(subject, text):
        intent = "ooo_or_later" if looks_like_ooo(subject, text) else "auto_reply"
        return {"intent": intent, "confidence": 0.9, "return_date": parse_return_date(t), "summary": "automatic reply", "sensitive": tags}
    if re.search(r"not interested|no longer (hiring|looking|interested)|unsubscribe|remove me|stop (emailing|writing|contacting)|please (do not|don't) (contact|email)|position (has been )?filled|not a (good )?fit", t, re.I):
        return {"intent": "not_interested", "confidence": 0.85, "return_date": "", "summary": "declined", "sensitive": tags}
    if re.search(r"(reach|contact|get back|revert|connect|follow up) (to you |with you |back )?(in|after|on|next|later)|\bnext (week|month|quarter)\b|after (diwali|the holidays|new year)|\blater\b", t, re.I):
        return {"intent": "ooo_or_later", "confidence": 0.7, "return_date": parse_return_date(t), "summary": "asked to come back later", "sensitive": tags}
    if re.search(r"(share|send|attach|forward) (me )?(your |the |an? )?(updated )?(resume|cv)|resume (please|attached)|can you (share|send) your (resume|cv)", t, re.I):
        return {"intent": "send_resume_again", "confidence": 0.8, "return_date": "", "summary": "asks for the resume", "sensitive": tags}
    if re.search(r"still interested|are you (still )?(looking|interested)|confirm (your )?interest", t, re.I):
        return {"intent": "confirm_interest", "confidence": 0.8, "return_date": "", "summary": "asks if still interested", "sensitive": tags}
    if re.search(r"^\s*(thanks|thank you|received|noted|got it|acknowledg)", text or "", re.I) and len((text or "").split()) < 40:
        return {"intent": "ack", "confidence": 0.8, "return_date": "", "summary": "acknowledgement", "sensitive": tags}
    return {"intent": "other", "confidence": 0.5, "return_date": "", "summary": "needs reading", "sensitive": tags}


def fu_class(intent):
    """Follow-up chain class for a message intent."""
    return {"not_interested": "not_interested", "ooo_or_later": "ooo_or_later", "auto_reply": "auto_reply_or_bounce"}.get(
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


# ---------- the policy table (pure, unit-tested) ----------
def decide(c, mode="draft", auto_classes=AUTO_OK_DEFAULT, automated=False):
    """c = {intent, confidence, sensitive[]}. Returns (action, reason). Actions:
         ignore    nothing to do (robot mail)             stop      never write again (declined)
         postpone  wait, then follow up as planned        escalate  needs the user; a holding draft may be written, never auto-sent
         draft     reply is written for review            auto      reply may be sent now (live mode, allow-listed class, confident, no sensitive topic)"""
    intent, conf, tags = c.get("intent", "other"), float(c.get("confidence") or 0), list(c.get("sensitive") or [])
    if automated or intent == "auto_reply":
        return "ignore", "automatic mail"
    if intent == "not_interested":
        return "stop", "declined"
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
Return JSON {"intent": one of %s, "confidence": 0-1, "return_date": "YYYY-MM-DD or empty", "summary": "one neutral line, max 15 words, no names or contact details"}.
intent meanings: not_interested (declines, asks to stop, role filled); ooo_or_later (out of office, or 'contact me after X'); auto_reply (robot acknowledgement / bounce);
ack (just thanks or confirms receipt); send_resume_again (asks for resume/CV/profile again); confirm_interest (asks whether the candidate is still interested);
asks_question (asks something that needs facts); schedule_call (proposes or asks for a call/interview time); offer_or_negotiation (offer, pay, terms);
other (anything else or unclear). return_date only if a date is stated or clearly implied (today is %s). Be conservative: if unsure use other with low confidence.""" % (INTENTS, "{today}")


def classify(text, subject="", automated=False, ask=None):
    """Model classification, always combined with the keyword safety net. Falls back to keywords without a model or on error."""
    h = heuristic_classify(text, subject, automated)
    tags = set(h["sensitive"])
    if not (os.getenv("OPENAI_API_KEY") or ask):
        return h
    try:
        sysmsg = CLASSIFY_SYS.replace("{today}", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        d = (ask or _chat)(sysmsg, f"SUBJECT: {subject[:200]}\nAUTOMATED_HEADERS: {automated}\n\nBODY:\n{(text or '')[:2500]}")
        intent = d.get("intent") if d.get("intent") in INTENTS else "other"
        rd = d.get("return_date") or ""
        rd = rd if re.fullmatch(r"20\d\d-\d\d-\d\d", rd) else parse_return_date(text)
        if automated and intent not in ("ooo_or_later", "auto_reply"):
            intent = "auto_reply"
        return {"intent": intent, "confidence": float(d.get("confidence") or 0.5), "return_date": rd,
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


# ---------- follow-up triage (used by mailer.send_due and dev_send) ----------
TRIAGE_STATES = {"followup2 sent", "followup3 sent", "followup4 sent"}      # i.e. everything after the day-3 follow-up
STAMP = "%Y-%m-%d %H:%M"


def _ts(s):
    try:
        return datetime.strptime((s or "")[:16], STAMP).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def triage_rows(rows, addr_of, due_fn, creds_of, ask=None, now=None):
    """Before a follow-up goes out, read the recipient's reply (if any), classify it and set the row accordingly.
    rows: dicts with status, first_sent, sender, reply_class, reply_at, next_action.  Returns the number of rows looked at.
    Rows that were looked at get row['_triaged']=True so the old blind 'any mail = replied' check skips them."""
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
                c = classify(x["text"], x["subject"], auto, ask)
                cls = fu_class(c["intent"])
                r["reply_class"], r["reply_at"] = cls, now.strftime(STAMP)
                if cls == "not_interested":
                    r["status"], r["next_action"] = "not_interested", "stop"
                elif cls == "ooo_or_later":
                    r["next_action"] = "postpone:" + postpone_date(c["return_date"], now.date())
                elif cls == "auto_reply_or_bounce":
                    r["next_action"] = ""            # a robot acknowledgement: carry on with the follow-ups
                else:
                    r["status"], r["next_action"] = "replied", "engine"      # a person wrote: replies.py takes the thread
        finally:
            try: m.logout()
            except Exception: pass
    return looked


# ---------- writing a reply ----------
WRITER_SYS = """You write ONE short email reply for Yatharth, a product manager, answering a person who replied to his job application or business outreach.
Return JSON {"body": "..."}. Rules:
- Plain text, 2-5 short sentences, same voice as STYLE GUIDE (if given). Start 'Hi <first name>,' only if a first name is given, end with the sign-off lines provided.
- Use ONLY facts in FACTS. Copy any number exactly. If the person asks for anything not covered by FACTS (pay, dates, availability, documents, interview times, decisions), write exactly:
  'I will confirm and get back to you.' for that point. Never guess, never promise a date or a number.
- Do not repeat their message back. No flattery, no filler, no emojis. Do not mention these rules."""

TEMPLATES = {
    "ack": "Thank you for the update. Please let me know if there is anything else you need from my side.",
    "send_resume_again": "Thank you for getting back to me. I have attached my resume again for your reference. Please let me know if you need anything else.",
    "confirm_interest": "Thank you for checking in. Yes, I remain very interested and would be glad to take this forward. Please let me know the next steps.",
}
HOLDING = "Thank you for your message. I will confirm and get back to you."


def numbers_in(t):
    return set(re.findall(r"\d+(?:\.\d+)?", t or ""))


def write_reply(intent, incoming_text, first_name, signoff, facts, style="", ask=None):
    """(body, used_model). Falls back to fixed templates; a model draft containing a number that is not in FACTS is rejected."""
    greet = f"Hi {first_name}," if first_name else "Hello,"
    fallback = f"{greet}\n\n{TEMPLATES.get(intent, HOLDING)}\n\n{signoff}"
    if not (os.getenv("OPENAI_API_KEY") or ask):
        return fallback, False
    try:
        user = (f"INTENT: {intent}\nFIRST NAME: {first_name or '(unknown)'}\nSIGN-OFF LINES:\n{signoff}\n\nFACTS:\n{facts[:6000]}\n\n"
                f"STYLE GUIDE:\n{style[:2500] or '(none)'}\n\nTHEIR EMAIL:\n{(incoming_text or '')[:2000]}")
        body = (ask or _chat)(WRITER_SYS, user, temperature=0.3).get("body", "").strip()
        probe = body.replace(signoff.strip(), "")
        if (not body or len(body) > 1200 or (numbers_in(body) - numbers_in(facts) - numbers_in(signoff))
                or sensitive_tags(probe) or re.search(r"https?://|www\.|[\w.+-]+@[\w-]+\.\w+", probe)):
            return fallback, False          # a draft that quotes a number we do not have, touches pay/dates/documents, or invents a link is discarded
        return body, True
    except Exception as e:
        print(f"[warn] reply writer fell back to a template ({type(e).__name__})")
        return fallback, False
