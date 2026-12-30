"""Are the dev-email replies automated or genuine? For every dev lead marked replied, reads the first reply in the sending mailbox, looks at robot headers, speed of reply, ticket / out-of-office wording
and whether a person wrote it, then writes one row per reply to tab 'dev_reply_analysis' (for you). The public log shows counts only: no names, addresses or message text."""
import collections, os, re
from datetime import timedelta
import gspread
import mailer, reply_core as core, tracker

AUTO_WORDS = [("out of office", r"out of (the )?office|on leave|away from (my )?(desk|email)|annual leave|currently away|will (be back|return)"),
              ("ticket / acknowledgement", r"ticket|case (no|number|#)|your (request|enquiry|inquiry|email|message) (has been |was )?(received|logged|registered)|we have received|thank you for (contacting|reaching|writing|your (email|enquiry|inquiry|message))|will (get back|respond|revert)|auto(matic)?(ally)? (generated|reply|response)|do not reply|this (mailbox|inbox) is not monitored|please do not respond"),
              ("tender portal notice", r"e-?procurement|eprocurement|tender (portal|no)|bid submission|registration (on|at) the portal|please (register|submit|visit|refer)")]
HUMAN_STOP = re.compile(r"not interested|no thanks|no thank you|unsubscribe|remove me|stop (sending|writing|emailing)", re.I)
wb = tracker.open_sheet().spreadsheet
rows = wb.worksheet("dev_leads").get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
accts = {a["user"].lower(): a["pw"] for a in mailer.senders()}
for pair in re.split(r"[;\n,]+", os.environ.get("DEV_SENDERS", "")):
    if ":" in pair:
        u, p = pair.split(":", 1); accts[u.strip().strip("'\"").lower()] = re.sub(r"[^A-Za-z0-9]", "", p)
replied = [r for r in rows[1:] if g(r, "status").startswith("replied")]
print(f"REPLYAN dev leads marked replied: {len(replied)}")
out, tally, by_src = [], collections.Counter(), collections.defaultdict(collections.Counter)
conn = {}
for r in replied:
    em, snd = g(r, "email"), g(r, "sender").lower()
    if snd not in accts: tally["mailbox not available"] += 1; continue
    try:
        if snd not in conn: conn[snd] = core.connect(snd, accts[snd])
        since = (core._ts(g(r, "first_sent")) or core.datetime.now(core.timezone.utc) - timedelta(days=60)) - timedelta(days=1)
        msgs = [m for m in core.messages_from(conn[snd], em, since)]
    except Exception as e:
        tally["could not read mailbox"] += 1; continue
    if not msgs: tally["reply not found in inbox"] += 1; continue
    m = msgs[0]; txt = m["text"] or ""; subj = m["subject"] or ""
    sent_at = core._ts(g(r, "first_sent")); delay = (m["date"] - sent_at).total_seconds() / 60 if sent_at else None
    robot_hdr = core.is_automated(m["headers"], m["from"], subj)
    kinds = [name for name, rx in AUTO_WORDS if re.search(rx, f"{subj}\n{txt[:900]}", re.I)]
    words = len(re.findall(r"\w+", core.strip_quotes(txt)))
    intent = core.heuristic_classify(core.strip_quotes(txt), subj, robot_hdr)["intent"]
    if robot_hdr or "out of office" in kinds: verdict = "AUTOMATED (robot headers / out-of-office)"
    elif "ticket / acknowledgement" in kinds or "tender portal notice" in kinds: verdict = "AUTOMATED (ticket / portal acknowledgement)"
    elif delay is not None and delay < 2 and words < 60: verdict = "LIKELY AUTOMATED (replied within 2 minutes)"
    elif HUMAN_STOP.search(txt[:600]): verdict = "GENUINE: person said no / stop"
    elif words >= 8: verdict = "GENUINE: written by a person"
    else: verdict = "UNCLEAR (very short)"
    tally[verdict.split(" (")[0].split(":")[0]] += 1; by_src[g(r, "source")[:22]][verdict.split(" (")[0].split(":")[0]] += 1
    snippet = re.sub(r"\s+", " ", core.strip_quotes(txt))[:260]
    out.append([g(r, "company"), em, g(r, "source")[:40], g(r, "pitch"), f"{delay:.0f} min" if delay is not None else "", verdict, intent, subj[:80], snippet])
print("REPLYAN verdicts:", dict(tally)); print("REPLYAN detail:", dict(collections.Counter(o[5] for o in out)), "| intents", dict(collections.Counter(o[6] for o in out)), "| median minutes to reply", sorted(float(o[4].split()[0]) for o in out if o[4])[len([o for o in out if o[4]])//2] if any(o[4] for o in out) else "n/a")
print("REPLYAN by source:", {k: dict(v) for k, v in by_src.items()})
try: tab = wb.worksheet("dev_reply_analysis"); tab.clear()
except gspread.WorksheetNotFound: tab = wb.add_worksheet("dev_reply_analysis", 100, 9)
tab.update(range_name="A1", values=[["company", "email", "source", "pitch", "time to reply", "verdict", "intent", "subject", "what they wrote (first 260 chars)"]] + out, value_input_option="RAW")
print(f"REPLYAN wrote {len(out)} rows to tab dev_reply_analysis")
