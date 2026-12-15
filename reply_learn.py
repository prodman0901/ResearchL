"""Learns how Yatharth writes and what people ask him, from real replies, for the reply engine (replies.py).

Reads, inside the workflow only:
  * up to 60 recent replies that recruiters / founders sent to our outreach (INBOX, threads we started), and
  * up to 40 of his own recent replies to other people (Sent mail, replies that are not our automated follow-ups),
removes emails, links, phone numbers and names, asks the model to distil a short STYLE-AND-FACTS guide, drops any guide line that
repeats the source wording, and writes the result ONLY to the private sheet tab 'reply_profile'.

This repo is public, so Actions logs are world-readable: this script prints COUNTS ONLY. No message text, subject, address, name or
guide line is ever printed, saved as an artifact or committed. Nobody but the sheet owner (and the model API call that does the
distilling, which receives the sanitised text) sees the raw replies.

  python reply_learn.py        re-run any time (workflow reply-learn.yml, manual); it replaces the previous guide
"""
import imaplib, json, os, re, sys
from datetime import datetime, timedelta, timezone

import reply_core as core

PROFILE_TAB = "reply_profile"
N_IN, N_OWN = core.env_int("LEARN_IN", 60), core.env_int("LEARN_OWN", 40)
DAYS = core.env_int("LEARN_DAYS", 240)

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL_RE = re.compile(r"https?://\S+|www\.\S+|\b[\w-]+\.(?:com|in|io|co|ai|org|net)(?:/\S*)?\b", re.I)
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{8,}\d")
GREET_RE = re.compile(r"^(\s*(?i:hi|hello|hey|dear|namaste|good (?:morning|afternoon|evening))\b[ ,]*)([A-Z][\w'-]+(?:[ \t]+[A-Z][\w'-]+)?)", re.M)
SIGN_RE = re.compile(r"((?i:thanks|thank you|regards|best regards|warm regards|kind regards|best|cheers|sincerely)[,!. ]*\n+)([A-Z][\w'-]+(?:[ \t]+[A-Z][\w'-]+){0,2})")


def sanitize(t, limit=700):
    """Text safe to send for distilling: no addresses, links, numbers that look like phones, greeting/sign-off names."""
    t = core.strip_quotes(t or "")
    t = EMAIL_RE.sub("[EMAIL]", t)
    t = URL_RE.sub("[LINK]", t)
    t = PHONE_RE.sub("[PHONE]", t)
    t = GREET_RE.sub(lambda m: m.group(1) + "[NAME]", t)
    t = SIGN_RE.sub(lambda m: m.group(1) + "[NAME]", t)
    t = re.sub(r"\n[-_=*]{3,}[\s\S]*$", "", t)                 # long signatures / disclaimers
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{2,}", "\n", t)).strip()[:limit]


def _ngrams(s, n=7):
    w = re.findall(r"[a-z0-9']+", s.lower())
    return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def validate_guide(lines, sources, n=7):
    """Keep only guide lines with no address/link/phone and no run of n consecutive words copied from a source message."""
    grams = set()
    for s in sources:
        grams |= _ngrams(s, n)
    keep, dropped = [], 0
    for sec, text in lines:
        text = (text or "").strip()
        if not text or EMAIL_RE.search(text) or URL_RE.search(text) or PHONE_RE.search(text) or (_ngrams(text, n) & grams):
            dropped += 1
            continue
        keep.append((sec, text))
    return keep, dropped


DISTIL_SYS = """You study real emails to build a short guide that lets an assistant answer email in the voice of ONE person, Yatharth (a product manager in India).
You get two groups, already stripped of names, addresses and links:
  OWN = replies Yatharth wrote himself.   IN = replies people wrote to his job applications and business outreach.
Return JSON {"guide": {"tone": [...], "greeting_and_signoff": [...], "length_and_structure": [...], "how_he_answers": [...],
"stated_facts": [...], "what_people_ask": [...], "avoid": [...]}}. Each value is a list of short plain-English lines (max 25 words each).
Rules: describe, never quote: do not copy any sentence or phrase longer than 5 words from the emails. No names, companies, addresses, links or phone numbers.
'stated_facts' = facts Yatharth himself stated in OWN that he would state again (for example how he describes his experience or location preference); only what OWN
clearly says; leave the list empty if none. 'what_people_ask' = the typical questions and requests in IN, with how often (rare/common). 'how_he_answers' = one line per
situation (acknowledgement, resume request, interest check, scheduling, pay or notice questions) saying what he actually does. If a group is empty say so in one line."""


def _find_sent(m):
    typ, boxes = m.list()
    for b in boxes or []:
        s = b.decode("utf-8", "ignore")
        if "\\Sent" in s:
            q = re.findall(r'"([^"]*)"', s)
            return q[-1] if q else s.split()[-1]
    return "[Gmail]/Sent Mail"


def collect(sp):
    import replies
    tgts, *_ = replies.targets(sp)
    boxes = replies.mailboxes()
    by_addr = {t["addr"]: t for t in tgts}
    by_msgid = {t["msgid"]: t for t in tgts if t["msgid"]}
    ours = set(by_msgid)
    since = datetime.now(timezone.utc) - timedelta(days=DAYS)
    inbound, own = [], []
    replies.SCAN_MAX = 4000
    for user, pw in boxes.items():
        mine = {k: v for k, v in by_addr.items() if v["account"] in (user, "")}
        try:
            found, seen = replies.scan(user, pw, mine, {k: v for k, v in by_msgid.items() if v["account"] in (user, "")}, since)
        except Exception as e:
            print(f"[warn] inbox scan failed ({type(e).__name__})"); continue
        for tgt, num, mid in found[-N_IN * 2:]:
            try:
                msg = replies.fetch_full(user, pw, num)
            except Exception:
                continue
            if msg and not core.is_automated(msg["headers"], msg["from"], msg["subject"]) and len(msg["text"].split()) >= 3:
                inbound.append(sanitize(msg["text"], 450))
        # his own replies: Sent mail that answers someone else's message (not our automated follow-ups, which answer our own first email)
        try:
            m = imaplib.IMAP4_SSL("imap.gmail.com"); m.login(user, pw)
            m.select(f'"{_find_sent(m)}"', readonly=True)
            typ, data = m.uid("SEARCH", None, f"(SINCE {since.strftime('%d-%b-%Y')})")
            uids = (data[0].split()[-600:] if typ == "OK" and data and data[0] else [])[::-1]
            cand = []
            for i in range(0, len(uids), 200):                  # headers 200 at a time; only replies to OTHER people's mail qualify
                t, d = m.uid("FETCH", b",".join(uids[i:i + 200]), "(UID BODY.PEEK[HEADER.FIELDS (IN-REPLY-TO SUBJECT)])")
                for part in (d or []) if t == "OK" else []:
                    um = re.search(rb"UID (\d+)", part[0]) if isinstance(part, tuple) else None
                    if not um:
                        continue
                    h = core.parse_message(part[1] + b"\r\n")
                    if h["in_reply_to"] and h["in_reply_to"] not in ours and not re.match(r"(?i)\s*(fwd?:)", h["subject"]):
                        cand.append(um.group(1))
            for uid in cand:
                if len(own) >= N_OWN * (1 if len(boxes) == 1 else 2):
                    break
                t, d = m.uid("FETCH", uid, "(BODY.PEEK[])")
                msg = core.parse_message(d[0][1]) if t == "OK" and d and d[0] else None
                if msg and len(msg["text"].split()) >= 4:
                    own.append(sanitize(msg["text"], 700))
            m.logout()
        except Exception as e:
            print(f"[warn] sent-mail read failed ({type(e).__name__})")
    return inbound[-N_IN:], own[:N_OWN]


def distil(inbound, own, ask=None):
    user = "OWN:\n" + "\n---\n".join(own) + "\n\nIN:\n" + "\n---\n".join(inbound)
    d = (ask or core._chat)(DISTIL_SYS, user[:60000]).get("guide", {})
    lines = []
    for sec, items in d.items():
        for it in (items if isinstance(items, list) else [items]):
            lines.append((str(sec), str(it)))
    return lines


def run(sp, ask=None):
    if not (os.getenv("OPENAI_API_KEY") or ask):
        print("OPENAI_API_KEY missing: nothing learned"); return
    inbound, own = collect(sp)
    print(f"read {len(inbound)} replies from people and {len(own)} of his own replies")
    if len(inbound) + len(own) < 5:
        print("too few messages to learn from; the existing guide (if any) is kept"); return
    lines, dropped = validate_guide(distil(inbound, own, ask), inbound + own)
    try:
        ws = sp.worksheet(PROFILE_TAB); ws.clear()
    except Exception:
        ws = sp.add_worksheet(PROFILE_TAB, 200, 3)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    ws.update(range_name="A1", values=[["updated", "section", "text"]] + [[stamp, s, t] for s, t in lines])
    print(f"reply_profile written: {len(lines)} guide lines ({dropped} dropped for copying source wording or containing contact details)")


if __name__ == "__main__":
    import gspread
    from google.oauth2.service_account import Credentials
    creds = Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]), scopes=["https://www.googleapis.com/auth/spreadsheets"])
    run(gspread.authorize(creds).open_by_key(os.environ["GOOGLE_SHEET_ID"]))
