"""Read-only experiment: can better methods find more relevant addresses for dev leads that have none? Counts only (logs are public); writes nothing.
Compares: (1) current site scrape, (2) wider scrape (more pages, mailto: links, JSON-LD), (3) pattern candidates from a person's name + mail-server check,
(4) real mailbox check over SMTP (only if outbound port 25 works from this runner)."""
import collections, os, random, re, smtplib, socket, string
from concurrent.futures import ThreadPoolExecutor
import devleads, emailcheck, sources, tracker

N = int(os.getenv("LAB_N", "120"))
def port25():
    try:
        s = socket.create_connection(("gmail-smtp-in.l.google.com", 25), timeout=8); s.close(); return True
    except Exception as e:
        print("LAB port 25 error:", type(e).__name__); return False
P25 = port25(); print("LAB outbound port 25 open:", P25)

sp = tracker.open_sheet().spreadsheet
v = sp.worksheet("dev_leads").get_all_values(); h = v[0]
rows = [dict(zip(h, r + [""] * len(h))) for r in v[1:]]
noem = [r for r in rows if not r["email"] and len((r["company"] or "")) >= 3 and not r["source"].startswith(("Tender portal", "Alert"))]
tend = [r for r in rows if r["source"].startswith("Tender portal") and r["email"]]
print(f"LAB dev_leads rows {len(rows)} | no email {len(noem)} | tender with email {len(tend)}")
random.seed(7); sample = random.sample(noem, min(N, len(noem)))

WIDE = ["", "/contact", "/contact-us", "/contact-us/", "/contacts", "/about", "/about-us", "/company", "/team", "/get-in-touch", "/reach-us", "/en/contact", "/privacy", "/privacy-policy", "/terms", "/legal", "/impressum", "/support", "/partners", "/sales"]
MAILTO = re.compile(r'mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})', re.I)
JSONLD = re.compile(r'"email"\s*:\s*"([^"]+@[^"]+)"', re.I)
BAD = re.compile(r"sentry|wixpress|noreply|no-reply|donotreply|privacy|abuse|legal|dpo|gdpr|press|jobs|careers|recruit|hr@|example|domain\.", re.I)

def wide(dom):
    out = []
    for p in WIDE:
        html = sources.page(f"https://{dom}{p}") or sources.page(f"https://www.{dom}{p}") or ""
        for e in MAILTO.findall(html) + JSONLD.findall(html) + sources.EMAIL_ANY.findall(sources.deobfuscate(html)):
            e = e.lower().strip(".")
            d = e.partition("@")[2]
            if (d == dom or d.endswith("." + dom)) and not BAD.search(e) and e not in out: out.append(e)
        if len(out) >= 4: break
    return out

def smtp_ok(addr, mxhost):
    try:
        s = smtplib.SMTP(mxhost, 25, timeout=10); s.ehlo("mail.example.com"); s.mail("check@example.com")
        c, _ = s.rcpt(addr); rnd = "".join(random.choices(string.ascii_lowercase, k=14)) + "@" + addr.split("@")[1]
        c2, _ = s.rcpt(rnd); s.quit(); return c in (250, 251), c2 in (250, 251)
    except Exception: return None, None

def one(r):
    res = {"dom": "", "cur": "", "wide": [], "pat": [], "mx": False}
    try:
        dom = sources.guess_domain(r["company"], "")
        if not dom: return res
        res["dom"] = dom; res["mx"] = emailcheck._has_mail_server(dom)
        res["cur"] = devleads.contact_email(dom)
        res["wide"] = wide(dom)
        if res["mx"]:
            nm = re.sub(r"[^a-z ]", "", (r["name"] or "").lower()).split()
            if len(nm) >= 2: res["pat"] = [f"{nm[0]}@{dom}", f"{nm[0]}.{nm[-1]}@{dom}", f"{nm[0][0]}{nm[-1]}@{dom}"]
            res["pat"] += [f"hello@{dom}", f"info@{dom}", f"contact@{dom}"]
    except Exception: pass
    return res

with ThreadPoolExecutor(max_workers=12) as ex: R = list(ex.map(one, sample))
n = len(R); c = collections.Counter()
for x in R:
    c["domain found"] += bool(x["dom"]); c["domain has mail server"] += x["mx"]
    c["current method found address"] += bool(x["cur"]); c["wide scrape found address"] += bool(x["wide"])
    c["wide only (current missed)"] += bool(x["wide"] and not x["cur"])
    c["any scraped address"] += bool(x["cur"] or x["wide"])
    c["generic/pattern candidates only"] += bool(x["mx"] and not (x["cur"] or x["wide"]) and x["pat"])
    c["scraped address passes hygiene"] += bool([e for e in ([x["cur"]] if x["cur"] else []) + x["wide"] if emailcheck.check(e)[0]])
print(f"LAB sample {n} leads without an address:"); [print(f"LAB   {k}: {v}") for k, v in c.items()]
named = sum(1 for r in sample if len((r['name'] or '').split()) >= 2); print("LAB leads with a full person name:", named)

if P25:
    chk = collections.Counter(); targets = []
    for x in R:
        if x["mx"] and x["pat"]: targets.append((x["pat"], x["dom"]))
    def vf(t):
        pats, dom = t
        try:
            import dns.resolver; mx = sorted(dns.resolver.resolve(dom, "MX"), key=lambda a: a.preference)[0].exchange.to_text().rstrip(".")
        except Exception: return None
        out = []
        for a in pats[:6]:
            ok, catch = smtp_ok(a, mx); out.append((ok, catch))
        return out
    with ThreadPoolExecutor(max_workers=8) as ex: V = [z for z in ex.map(vf, targets[:60]) if z]
    for z in V:
        chk["domains checked"] += 1
        if any(c2 for _, c2 in z): chk["catch-all (cannot verify)"] += 1
        elif any(o for o, _ in z): chk["at least one address confirmed"] += 1
        elif all(o is None for o, _ in z): chk["server would not answer"] += 1
        else: chk["none confirmed"] += 1
    print("LAB SMTP mailbox check:", dict(chk))
else:
    print("LAB SMTP mailbox check skipped (port 25 blocked on this runner)")

# tender contacts already in the sheet: how many still pass hygiene and sit on the issuing body's own domain
bad = sum(1 for r in tend if not emailcheck.check(r["email"])[0]); print(f"LAB tender rows with address: {len(tend)}; failing hygiene now: {bad}")
