"""Read-only RCA of delivery failures: reads the mailer-daemon bounce messages of every sending mailbox (last BOUNCE_DAYS days), pulls out the failed recipient and the reason,
then joins each failed address with how we found it (dev_leads / sent_log). Prints COUNTS only; addresses are masked (logs are public)."""
import collections, email, imaplib, os, re, sys
from email.header import decode_header, make_header
import mailer, tracker

DAYS = int(os.getenv("BOUNCE_DAYS", "14"))
ADDR = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
RCPT = [re.compile(p, re.I) for p in (
    r"Final-Recipient:\s*rfc822;\s*<?([^\s<>;]+@[^\s<>;]+)", r"Original-Recipient:\s*rfc822;\s*<?([^\s<>;]+@[^\s<>;]+)",
    r"wasn.t delivered to\s+<?([^\s<>]+@[^\s<>]+)", r"couldn.t be delivered to\s+<?([^\s<>]+@[^\s<>]+)",
    r"following recipient[s]? failed permanently:\s*<?([^\s<>]+@[^\s<>]+)", r"to the following recipients?:\s*<?([^\s<>]+@[^\s<>]+)")]
REASONS = [("address not found / no such user", r"address not found|5\.1\.1|user unknown|no such user|does not exist|unknown user|invalid mailbox|recipient (?:address )?rejected"),
           ("domain not found / no mail server", r"domain .{0,40}not found|dns error|5\.1\.2|nxdomain|no mx|host or domain name not found|couldn.t find the domain"),
           ("mailbox full", r"mailbox (?:is )?full|over quota|5\.2\.2|quota"),
           ("blocked / spam / policy", r"5\.7\.\d|blocked|spam|policy|denied|reputation|rate limit|unsolicited"),
           ("temporary / timeout", r"4\.\d\.\d|timeout|try again|temporar")]
ROLE = re.compile(r"^(info|contact|hello|hi|support|sales|admin|office|enquir|inquir|mail|team|hr|careers?|jobs?|recruit|hiring|talent|tender|procurement|purchase|ceo|founder|press|media|billing|accounts?|service|help)", re.I)
mask = lambda a: (a.split("@")[0][:2] + "***@" + a.split("@")[-1].split(".")[0][:3] + "***." + a.split(".")[-1]) if "@" in a else a

def accounts():
    out = [(a["user"].lower(), a["pw"]) for a in mailer.senders()]
    for pair in re.split(r"[;\n,]+", os.environ.get("DEV_SENDERS", "")):
        if ":" in pair:
            u, p = pair.split(":", 1); out.append((u.strip().strip("'\"").lower(), re.sub(r"[^A-Za-z0-9]", "", p)))
    seen, res = set(), []
    for u, p in out:
        if u not in seen: seen.add(u); res.append((u, p))
    return res

def text_of(msg):
    parts = []
    for p in msg.walk():
        if p.get_content_maintype() in ("text", "message"):
            try: parts.append((p.get_payload(decode=True) or b"").decode("utf-8", "ignore"))
            except Exception:
                try: parts.append(str(p.get_payload()))
                except Exception: pass
    return "\n".join(parts)

fails = []      # (mailbox, recipient, reason)
for user, pw in accounts():
    box = mask(user)
    try:
        m = imaplib.IMAP4_SSL("imap.gmail.com"); m.login(user, pw); m.select("INBOX", readonly=True)
    except Exception as e:
        print(f"BOUNCE [warn] {box} cannot log in: {str(e)[:60]}"); continue
    since = (__import__("datetime").datetime.utcnow() - __import__("datetime").timedelta(days=DAYS)).strftime("%d-%b-%Y")
    typ, data = m.search(None, f'(FROM "mailer-daemon" SINCE {since})')
    ids = data[0].split() if typ == "OK" else []
    n = 0
    for num in ids:
        t, md = m.fetch(num, "(BODY.PEEK[])")
        if t != "OK" or not md or not md[0]: continue
        msg = email.message_from_bytes(md[0][1]); body = text_of(msg)
        rc = ""
        for rx in RCPT:
            f = rx.search(body)
            if f: rc = f.group(1).strip(".,;>)").lower(); break
        if not rc or rc == user: continue
        low = body.lower(); why = "other"
        for name, rx in REASONS:
            if re.search(rx, low): why = name; break
        fails.append((box, rc, why)); n += 1
    print(f"BOUNCE mailbox {box}: {len(ids)} bounce messages in {DAYS} days, {n} parsed")
    try: m.logout()
    except Exception: pass

print(f"BOUNCE TOTAL parsed failures: {len(fails)} (unique recipients {len({r for _, r, _ in fails})})")
print("BOUNCE by reason:", dict(collections.Counter(w for _, _, w in fails).most_common()))
print("BOUNCE by mailbox:", dict(collections.Counter(b for b, _, _ in fails).most_common()))

sp = tracker.open_sheet().spreadsheet
dev = {}
try:
    v = sp.worksheet("dev_leads").get_all_values(); h = v[0]
    for r in v[1:]:
        r = dict(zip(h, r + [""] * len(h))); dev[r["email"].lower()] = r
except Exception as e: print("BOUNCE [warn] dev_leads:", str(e)[:60])
job = {}
try:
    v = sp.worksheet("sent_log").get_all_values(); h = v[0]
    for r in v[1:]:
        r = dict(zip(h, r + [""] * len(h))); job[r["to"].lower()] = r
except Exception as e: print("BOUNCE [warn] sent_log:", str(e)[:60])

uniq = {}
for b, rc, w in fails: uniq.setdefault(rc, (b, w))
kind = collections.Counter(); src = collections.Counter(); pitch = collections.Counter(); loc = collections.Counter(); tld = collections.Counter(); why_by_src = collections.defaultdict(collections.Counter)
weird = collections.Counter()
for rc, (b, w) in uniq.items():
    lp, dom = rc.split("@", 1)
    d = dev.get(rc); j = job.get(rc)
    k = "dev lead" if d else "job email" if j else "not in sheets"
    kind[k] += 1
    s = (d or {}).get("source") or ("job email" if j else "?")
    src[s[:28]] += 1; why_by_src[s[:28]][w] += 1
    if d: pitch[d.get("pitch", "?")] += 1
    loc["role inbox (info@, hr@...)" if ROLE.match(lp) else "personal-looking (first.last / name)" if re.search(r"[a-z]{2,}[._-][a-z]{2,}", lp) else "other"] += 1
    tld[dom.split(".")[-1]] += 1
    if re.search(r"[A-Z]", rc) or len(lp) < 2 or lp.endswith((".", "-", "_")) or re.search(r"\d{4,}", lp) or dom.count(".") > 3 or re.search(r"\.(png|jpg|gif|pdf|js|css)$", dom): weird["malformed-looking"] += 1
print("BOUNCE unique failed addresses by origin:", dict(kind))
print("BOUNCE by lead source:", dict(src.most_common(12)))
print("BOUNCE by pitch:", dict(pitch.most_common(10)))
print("BOUNCE by local-part type:", dict(loc)); print("BOUNCE by TLD:", dict(tld.most_common(10))); print("BOUNCE malformed-looking:", dict(weird))
for s, c in list(why_by_src.items())[:8]: print("BOUNCE reason within source", s, dict(c))
# domains that account for many failures: first 3 letters only
dc = collections.Counter(rc.split("@")[1].split(".")[0][:3] + "***" for rc in uniq)
print("BOUNCE repeated domains:", {k: v for k, v in dc.most_common(8) if v >= 3})
# share of all dev first emails that bounced
sent_dev = sum(1 for r in dev.values() if r.get("first_sent"))
print(f"BOUNCE dev first emails sent (all time): {sent_dev}; dev leads with a bounce: {sum(1 for rc in uniq if rc in dev)}")

# ---- per lead source: how many first emails went out vs how many bounced, and what the bounced addresses look like (counts only)
WEBMAIL = re.compile(r"^(gmail|yahoo|hotmail|outlook|proton|icloud|rediff|aol)\.", re.I)
def nrm(s): return (s or "").split(" - ")[0][:26] or "?"
sent_by = collections.Counter(); bad_by = collections.Counter(); st_by = collections.defaultdict(collections.Counter)
for e, r in dev.items():
    if r.get("first_sent"):
        sent_by[nrm(r.get("source"))] += 1
        if e in uniq: bad_by[nrm(r.get("source"))] += 1
for e, r in dev.items():
    if e in uniq:
        s = nrm(r.get("source")); lp, dom = e.split("@", 1)
        st_by[s]["role inbox" if ROLE.match(lp) else "personal"] += 1
        st_by[s]["webmail" if WEBMAIL.match(dom) else "company domain"] += 1
        co = re.sub(r"[^a-z0-9]", "", (r.get("company") or "").lower())
        if co and dom.split(".")[0] and (dom.split(".")[0] in co or co[:6] in dom): st_by[s]["domain matches company"] += 1
        else: st_by[s]["domain differs from company"] += 1
print("BOUNCE ---- per source (first emails sent -> bounced, rate):")
for s, n in sent_by.most_common(14):
    b = bad_by.get(s, 0); print(f"BOUNCE   {s}: sent {n}, bounced {b} ({round(100*b/max(n,1))}%) | {dict(st_by[s])}")
# bounced addresses whose lead is no longer in dev_leads or never marked sent
print("BOUNCE ---- bounced recipients not matched to a dev lead row:", sum(1 for rc in uniq if rc not in dev and rc not in job))
