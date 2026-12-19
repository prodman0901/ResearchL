"""Daily business intelligence: funding news and newsletters -> companies to approach, for jobs and for dev work.

  funding feeds   (intel_sources.txt)  -> startups that just raised / launched / expanded
  career feeds                         -> job postings listed in jobs newsletters
  freelance feeds                      -> companies and founders whose problems you can solve

collect() reads the feeds, asks the model to pull out the companies, finds each company's website and a contact address,
and records them in the 'intel' tab. Then:
  dev_leads()   -> lead dicts for devleads.py (its dedupe, enrichment and sender do the rest)
  job_rows()    -> rows for the main sheet: 'open application' rows for funded Indian companies (no role needs to be open),
                   and the real jobs listed in the career newsletters. The mailer then writes and queues the email.

  python intel.py collect      read the feeds now and print what was found (also fills the intel tab)
"""
import html, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import xml.etree.ElementTree as ET

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept": "application/rss+xml, application/xml, text/xml, */*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}
TAB, SEEN_TAB = "intel", "intel_seen"
HEADER = ["found", "kind", "source", "company", "event", "round", "amount_usd_m", "country", "sector", "website", "domain",
          "job_email", "dev_email", "signal", "title", "location", "item_url"]
FRESH_DAYS = int(os.getenv("INTEL_FRESH_DAYS", "3"))          # only items published in the last N days
MAX_ITEMS = int(os.getenv("INTEL_MAX_ITEMS", "250"))          # per run, caps OpenAI cost
RESOLVE_MAX = int(os.getenv("INTEL_RESOLVE_MAX", "150"))      # companies whose website/contacts are looked up per run
JOB_ROWS_MAX = int(os.getenv("INTEL_JOB_ROWS_MAX", "15"))     # 'open application' emails queued per day (real roles are never crowded out)
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
USAGE = {"in": 0, "out": 0}
INDIA_SOURCES = {"Inc42", "Entrackr", "YourStory"}
SAFE_LOCAL = re.compile(r"(founders?|ceo|hello|hi|contact|info|team|business|office|enquiries|inquiries|partnerships|careers|jobs|hr|talent|people)$")
NS = {"c": "http://purl.org/rss/1.0/modules/content/", "a": "http://www.w3.org/2005/Atom"}


def sources():
    out = []
    for ln in open(os.path.join(HERE, "intel_sources.txt")):
        if "|" in ln and not ln.lstrip().startswith("#"):
            k, n, u = [x.strip() for x in ln.split("|", 2)]
            out.append((k, n, u))
    return out


# ---------- 1) read the feeds ----------
def _text(h, links=False):
    h = html.unescape(h or "")
    if links:
        h = re.sub(r'<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', lambda m: f"{re.sub(r'<[^>]+>', '', m.group(2))} ({m.group(1)})", h, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()


def read_feed(kind, name, url, since):
    err = ""
    for u in url.split():                              # several addresses may be listed; the first that answers is used
        try:
            r = requests.get(u, headers=UA, timeout=25)
            if r.status_code != 200:
                err = f"HTTP {r.status_code}"; continue
            root = ET.fromstring(r.content)
            break
        except Exception as e:
            err = type(e).__name__
    else:
        return None, err
    items = []
    for it in list(root.iter("item")) + list(root.iter("{http://www.w3.org/2005/Atom}entry")):
        title = it.findtext("title") or it.findtext("a:title", namespaces=NS) or ""
        link = it.findtext("link") or (it.find("a:link", NS).get("href") if it.find("a:link", NS) is not None else "") or ""
        when = it.findtext("pubDate") or it.findtext("a:updated", namespaces=NS) or it.findtext("a:published", namespaces=NS) or ""
        try:
            dt = parsedate_to_datetime(when) if "," in when else datetime.fromisoformat(when.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            dt = datetime.now(timezone.utc)
        if dt < since:
            continue
        body = it.findtext("c:encoded", namespaces=NS) or it.findtext("description") or it.findtext("a:content", namespaces=NS) or it.findtext("a:summary", namespaces=NS) or ""
        limit = {"funding": 700, "career": 7000, "freelance": 4500}[kind]
        items.append({"kind": kind, "source": name, "title": _text(title), "url": link.strip(), "text": _text(body, links=(kind == "career"))[:limit]})
    return items, ""


def fetch_all(sources_list, since):
    items, report = [], []
    with ThreadPoolExecutor(8) as ex:
        for (k, n, u), (got, err) in zip(sources_list, ex.map(lambda s: read_feed(*s, since), sources_list)):
            report.append((n, k, len(got) if got is not None else None, err))
            items += got or []
    return items, report


# ---------- 2) pull companies out of the items ----------
PROMPTS = {
    "funding": """You read startup news items and list the companies each one reports on.
Return JSON {"items":[{"idx":<item number>,"company":"","event":"funding|acquisition|launch|expansion|other","round":"","amount_usd_m":null,
"country":"","sector":"","website":"","signal":""}]}.
Rules: 'country' only when the text names the country or one of its cities, otherwise empty (never guess from the company name). Only the company that raised money, launched a product or expanded (not the investors, not the acquirer). A digest item that
names several companies gets one entry per company. Skip opinion pieces, market reports, events, layoffs, regulation news and very large
public companies. 'country' is the company's home country if the text says or implies it, else empty. 'website' only if stated.
'signal' is one factual sentence (max 30 words) from the item. Never invent anything; leave a field empty when it is not stated.
Amounts in other currencies: convert roughly to USD millions (1 crore INR = 0.12, 1 lakh = 0.0012).""",
    "career": """You read job-newsletter posts and list every individual job posting in them.
Return JSON {"items":[{"idx":<post number>,"title":"","company":"","location":"","url":"","remote":false}]}.
'url' is the link given for that job (in brackets after its text); if the post gives no link for a job, leave it empty. One entry per job.
Do not list the newsletter's own sponsors, events or ads. Never invent a company, title or location.""",
    "freelance": """You read newsletter essays and list companies that look like they could need software or product help: they are launching a
product, raising money, expanding their team, or the essay describes a concrete operational or product problem they have.
Return JSON {"items":[{"idx":<essay number>,"company":"","event":"funding|launch|expansion|problem","country":"","sector":"","website":"",
"signal":"","need":"website|saas|dashboard|automation|ai|data|mobile|internal_tool"}]}.
'signal' is the problem or news in one sentence (max 30 words), taken from the essay. Skip venture firms, big public companies, the
newsletter itself and generic examples. Return an empty list if nothing fits. Never invent anything.""",
}
BATCH = {"funding": 15, "career": 3, "freelance": 3}


def _chat(system, user):
    from openai import OpenAI
    r = OpenAI(api_key=os.environ["OPENAI_API_KEY"]).chat.completions.create(
        model=MODEL, temperature=0, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    u = getattr(r, "usage", None)
    if u:
        USAGE["in"] += u.prompt_tokens; USAGE["out"] += u.completion_tokens
    return json.loads(r.choices[0].message.content).get("items", [])


# ---------- no-model extraction (used when OpenAI has no credit or no key) ----------
_VERBS = r"raises?|raised|secures?|secured|bags?|bagged|lands?|landed|closes?|closed|nabs?|nabbed|gets|picks? up|mops? up|receives?|banks?|snags?|scoops?|garners?|attracts?|completes?|announces?"
_CO = re.compile(r"^\s*(?P<co>[A-Z0-9][\w&'\u2019.\- ]{1,60}?)\s+(?:%s)\b" % _VERBS)
_AMT = re.compile(r"(US\$|\$|USD|Rs\.?|INR|\u20b9|\u20ac|\u00a3)\s?([\d,.]+)\s?(million|mn|m|billion|bn|b|crore|cr|lakh|lakhs|k)?\b", re.I)
_RND = re.compile(r"\b(pre-?seed|seed|pre-?series [a-e]|series [a-f]\+?|bridge|growth round|angel)\b", re.I)
_SKIP = re.compile(r"layoff|lays off|shuts? down|acquires?|acquired|acquisition|ipo|files? for|report|survey|opinion|how |why |what |top \d+|weekly|digest", re.I)


def _usd_m(sym, num, unit):
    try:
        v = float(num.replace(",", ""))
    except ValueError:
        return ""
    u = (unit or "").lower()
    mult = {"million": 1, "mn": 1, "m": 1, "billion": 1000, "bn": 1000, "b": 1000, "k": 0.001}.get(u)
    if sym.lower().startswith(("rs", "inr", "\u20b9")):
        mult = {"crore": 0.12, "cr": 0.12, "lakh": 0.0012, "lakhs": 0.0012, "million": 0.012, "mn": 0.012, "m": 0.012}.get(u)
    elif u in ("crore", "cr", "lakh", "lakhs"):
        mult = None
    return round(v * mult, 2) if mult else ""


def rule_extract(kind, chunk):
    """Funding headlines -> the same item dicts the model returns, by pattern ('X raises $5M Series A'). Other kinds need the model."""
    out = []
    if kind != "funding":
        return out
    for n, c in enumerate(chunk):
        title = re.sub(r"\s+", " ", c.get("title") or "").strip()
        if not title or _SKIP.search(title):
            continue
        m = _CO.match(title)
        if not m:
            continue
        co = m.group("co").strip(" -:,")
        if len(co.split()) > 5 or not co[0].isupper() and not co[0].isdigit():
            continue
        am = _AMT.search(title); rd = _RND.search(title)
        out.append({"idx": n, "company": co, "event": "funding", "round": rd.group(1).title() if rd else "",
                    "amount_usd_m": _usd_m(*am.groups()) if am else "", "country": "", "sector": "", "website": "",
                    "signal": title[:200]})
    return out


def extract(items, ask=None):
    ask = ask or _chat
    out, rules_only = [], False
    for kind in ("funding", "career", "freelance"):
        mine = [i for i in items if i["kind"] == kind]
        for s in range(0, len(mine), BATCH[kind]):
            chunk = mine[s:s + BATCH[kind]]
            user = "\n\n".join(f"[{n}] {c['title']}\n{c['text']}" for n, c in enumerate(chunk))
            try:
                got = rule_extract(kind, chunk) if (rules_only or not os.getenv("OPENAI_API_KEY")) and ask is _chat else ask(PROMPTS[kind], user)
            except Exception as e:
                print(f"[warn] extract {kind}: {type(e).__name__}: {e}", file=sys.stderr)
                if re.search(r"insufficient_quota|no credits|billing|429", str(e)):
                    rules_only = True                      # no model credit: carry on with the pattern extractor
                    got = rule_extract(kind, chunk)
                else:
                    continue
            for g in got:
                try:
                    src = chunk[int(g.get("idx", -1))]
                except (ValueError, IndexError, TypeError):
                    continue
                co = (g.get("company") or "").strip()
                if len(co) < 2 or len(co) > 80:
                    continue
                out.append({"kind": kind, "source": src["source"], "item_url": src["url"], "company": co,
                            "event": g.get("event") or "", "round": g.get("round") or "",
                            "amount_usd_m": g.get("amount_usd_m") if isinstance(g.get("amount_usd_m"), (int, float)) else "",
                            "country": (g.get("country") or "").strip(), "sector": g.get("sector") or "",
                            "website": (g.get("website") or "").strip(), "signal": (g.get("signal") or src["title"])[:300],
                            "title": g.get("title") or "", "location": g.get("location") or "",
                            "job_url": g.get("url") or "", "remote": bool(g.get("remote"))})
    return out


# ---------- 3) website and contacts ----------
def resolve(entries):
    import sources as S, devleads
    todo = [e for e in entries if e["kind"] != "career"][:RESOLVE_MAX]

    def one(e):
        try:
            dom = S.guess_domain(e["company"], e["website"])
            e["domain"] = dom
            if dom:
                e["job_email"] = (S.site_emails(dom) or [""])[0]
                e["dev_email"] = devleads.contact_email(dom)
        except Exception:
            pass
    with ThreadPoolExecutor(12) as ex:
        list(ex.map(one, todo))
    print(f"INTEL resolve: {len(todo)} companies, {sum(1 for e in todo if e.get('domain'))} websites, "
          f"{sum(1 for e in todo if e.get('job_email'))} hiring addresses, {sum(1 for e in todo if e.get('dev_email'))} business addresses")
    return entries


def _country(e):
    """The country the text states; the Indian news sites default to India (they cover Indian startups); otherwise unknown."""
    if e["country"]:
        return e["country"]
    return "India" if e["source"] in INDIA_SOURCES else ""


# ---------- 4) the sheet ----------
def _tab(sp, name, header):
    try:
        ws = sp.worksheet(name)
    except Exception:
        ws = sp.add_worksheet(name, 3000, len(header)); ws.update(range_name="A1", values=[header]); ws.freeze(rows=1)
    return ws


def collect(sp, ask=None, dry=False):
    """Read every feed, add new companies to the intel tab. Safe to run any number of times a day."""
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=FRESH_DAYS)
    seen_ws = _tab(sp, SEEN_TAB, ["item_url"])
    seen = set(seen_ws.col_values(1))
    items, report = fetch_all(sources(), since)
    for n, k, c, err in report:
        print(f"INTEL feed {n} ({k}): " + (f"{c} fresh items" if c is not None else f"skipped ({err})"))
    items = [i for i in items if i["url"] and i["url"] not in seen][:MAX_ITEMS]
    if not items or not (os.getenv("OPENAI_API_KEY") or ask):
        print(f"INTEL: {len(items)} new items; nothing to extract")
        return []
    entries = extract(items, ask)
    resolve(entries)
    try:
        sync_contacts(sp, entries)
    except Exception as e:
        print(f"[warn] contacts sync: {e}", file=sys.stderr)
    ws = _tab(sp, TAB, HEADER)
    cut = (now - timedelta(days=30)).strftime("%Y-%m-%d")
    have = {(r[3].lower(), r[1]) for r in ws.get_all_values()[1:] if len(r) > 16 and r[1] != "career" and r[0] >= cut}   # a company once per kind per 30 days
    have |= {(r[3].lower(), r[16].lower()) for r in ws.get_all_values()[1:] if len(r) > 16 and r[1] == "career"}
    rows, added = [], []
    for e in entries:
        key = (e["company"].lower(), e["kind"]) if e["kind"] != "career" else (e["company"].lower(), (e["job_url"] or e["item_url"]).lower())
        if key in have:
            continue
        have.add(key)
        e["country"] = _country(e)
        rows.append([now.strftime("%Y-%m-%d"), e["kind"], e["source"], e["company"], e["event"], e["round"], e["amount_usd_m"], e["country"],
                     e["sector"], e["website"], e.get("domain", ""), e.get("job_email", ""), e.get("dev_email", ""), e["signal"], e["title"],
                     e["location"], e["job_url"] or e["item_url"]])
        added.append(e)
    if not dry:
        if rows:
            ws.append_rows(rows, value_input_option="RAW", insert_data_option="INSERT_ROWS")
        seen_ws.append_rows([[i["url"]] for i in items], value_input_option="RAW", insert_data_option="INSERT_ROWS")
    usd = (USAGE["in"] * float(os.getenv("OPENAI_IN_PER_M", "0.15")) + USAGE["out"] * float(os.getenv("OPENAI_OUT_PER_M", "0.60"))) / 1e6
    by = {}
    for e in added:
        by[e["kind"]] = by.get(e["kind"], 0) + 1
    print(f"INTEL: {len(items)} new items -> {len(added)} companies/jobs {by} (OpenAI ~${usd:.3f})")
    return added


def _recent(sp, days=7):
    try:
        vals = sp.worksheet(TAB).get_all_values()
    except Exception:
        return []
    out, cut = [], (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    for r in vals[1:]:
        r = r + [""] * len(HEADER)
        d = dict(zip(HEADER, r))
        if d["found"] >= cut:
            out.append(d)
    return out


# ---------- 5) consumers ----------
def dev_leads(sp=None):
    """Lead dicts for devleads.py: freshly funded or launching companies, and companies named in the freelance newsletters."""
    import devleads
    if sp is None:
        sp = _open()
    out = []
    for d in _recent(sp):
        if d["kind"] == "career" or not d["company"]:
            continue
        if d["kind"] == "funding" and d["event"] not in ("funding", "launch", "expansion"):
            continue
        label = "Funding" if d["kind"] == "funding" else "Intel newsletter"
        txt = d["signal"] + (f" Raised ${d['amount_usd_m']}M {d['round']}." if d["amount_usd_m"] else "")
        l = devleads.lead(f"{label} {d['source']}", f"{d['company']}: {txt}", d["item_url"], company=d["company"], email=d["dev_email"])
        l["country"] = d["country"]
        out.append(l)
    print(f"INTEL dev leads: {len(out)}")
    return out


def job_rows(sp, seen, now):
    """Rows for the main sheet (tracker.HEADER minus the last three columns, which tracker fills)."""
    import roles, tracker
    from roles import ROLE_RE, blocked_company, excluded, role_type
    rows, spec = [], 0
    recent = sorted(_recent(sp), key=lambda d: -(float(d["amount_usd_m"]) if str(d["amount_usd_m"]).replace(".", "").isdigit() else 0))   # biggest rounds first; nothing is filtered out
    for d in recent:
        co = d["company"]
        if not co or blocked_company(co, d["domain"], d["signal"]):
            continue
        if d["kind"] == "career":                         # a real job listed in a jobs newsletter
            title = d["title"]
            url = d["item_url"] if d["item_url"] else ""
            if not title or not ROLE_RE.search(title) or excluded(title) or not url or url in seen:
                continue
            seen.add(url)
            job = dict(source=f"Newsletter: {d['source']}", title=title, company=co, company_url="", location=d["location"], posted=d["found"],
                       url=url, apply_url=url, desc=d["signal"], exp="")
            rows.append(tracker.job_to_row(job, now))
        elif d["kind"] == "funding" and d["country"] == "India" and d["event"] in ("funding", "launch", "expansion"):
            url = f"{d['item_url']}#{d['domain'] or co.lower()}"
            if url in seen or spec >= JOB_ROWS_MAX:
                continue
            seen.add(url)
            fund = f" It raised ${d['amount_usd_m']}M{(' (' + d['round'] + ')') if d['round'] else ''}." if d["amount_usd_m"] else ""
            text = (f"Product Manager (open application) | {co} | India\nNo role advertised\n{d['signal']}{fund}\n"
                    f"Source: {d['source']} {d['found']}\nApply: {d['website'] or d['domain'] or d['item_url']}")
            email = d["job_email"] or (d["dev_email"] if SAFE_LOCAL.match(d["dev_email"].split("@")[0].lower()) else "")   # hiring address, else a founder/general business address
            spec += bool(email)
            rows.append([now, f"Funding: {d['source']}", d["found"], "", "", "Email" if email else "Apply link", email, "", d["item_url"],
                         "yes" if email else "no", text, "", "", "", url, 55, "PM", "funded company, no role advertised",
                         "Queued: email" if email else "To do: no contact found", co, f"Funding: {d['source']}"])
    print(f"INTEL job rows: {len(rows)} ({spec} open-application emails)")
    return rows


def company_names(sp):
    """Every company intel has found (funding, newsletters, jobs lists): added to the daily company / job-board search in sources.py."""
    try:
        vals = sp.worksheet(TAB).get_all_values()[1:]
    except Exception:
        return []
    return list(dict.fromkeys(r[3].strip() for r in vals if len(r) > 3 and r[3].strip()))


def sync_contacts(sp, entries):
    """Put the addresses intel found into the company_contacts tab, which the job search reads when it finds a role at that company."""
    got = [(e["company"], e.get("domain", ""), e.get("job_email", "") or "") for e in entries if e.get("domain")]
    if not got:
        return
    try:
        tab = sp.worksheet("company_contacts")
    except Exception:
        tab = sp.add_worksheet("company_contacts", 3000, 4); tab.update(range_name="A1", values=[["company", "domain", "emails", "checked"]])
    rows = tab.get_all_values()
    have = {r[0].lower(): n for n, r in enumerate(rows, start=1) if n > 1 and r and r[0]}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    new, ups = [], []
    for co, dom, em in got:
        n = have.get(co.lower())
        if n is None:
            new.append([co, dom, em, today]); have[co.lower()] = -1
        elif em and not (rows[n - 1][2:3] or [""])[0].strip():          # known company that had no address yet
            ups.append({"range": f"B{n}:D{n}", "values": [[dom, em, today]]})
    if new:
        tab.append_rows(new, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    if ups:
        tab.batch_update(ups, value_input_option="RAW")
    print(f"INTEL contacts: {len(new)} companies added to company_contacts, {len(ups)} updated")


def careers_jobs(sp):
    """Careers pages of the companies intel found (a different slice each day): roles matching the usual filters come back as job listings."""
    import sources as S
    try:
        vals = sp.worksheet(TAB).get_all_values()[1:]
    except Exception:
        return []
    doms = list(dict.fromkeys(r[10] for r in vals if len(r) > 10 and r[10]))
    cap = int(os.getenv("INTEL_CAREERS_MAX", "120"))
    start = (datetime.now(timezone.utc).toordinal() * cap) % max(len(doms), 1)
    pick = (doms[start:] + doms[:start])[:cap]
    def one(d):
        out = []
        for p in ("careers", "jobs"):
            try:
                got = S.careers_page(f"https://{d}/{p}")
                if got:
                    out += got; break
            except Exception:
                pass
        return out
    with ThreadPoolExecutor(8) as ex:
        res = [j for r in ex.map(one, pick) for j in r]
    print(f"INTEL careers pages: {len(pick)} companies checked, {len(res)} role links found")
    return res


def _open():
    import gspread
    from google.oauth2.service_account import Credentials
    creds = Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
                                                  scopes=["https://www.googleapis.com/auth/spreadsheets"])
    return gspread.authorize(creds).open_by_key(os.environ["GOOGLE_SHEET_ID"])


if __name__ == "__main__":
    sp = _open()
    got = collect(sp, dry="--dry" in sys.argv)
    for e in got[:40]:
        print(f"  {e['kind']:9s} {e['source'][:18]:18s} {e['company'][:30]:30s} {e['country'][:12]:12s} {e['event'][:10]:10s} {e['round'][:10]:10s} {e['signal'][:70]}")
