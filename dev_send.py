"""Sends dev-project outreach from tab dev_leads. OFF unless DEV_SEND=true and DEV_SENDERS (a separate Gmail) + DEV_NAME + DEV_PORTFOLIO are set.
Account order: job accounts first (spare quota only, and only when no job email is queued), then the dedicated 4th account DEV_SENDERS. Follow-ups on days 1,3,7,14,30; reply or bounce stops the chain."""
import os, random, re, smtplib, ssl, sys, time
from datetime import datetime, timedelta, timezone
import mailer
from devleads import HEADER as _BASE_HEADER, TAB

HEADER = _BASE_HEADER + ["reply_class", "reply_at", "next_action", "checkin_log", "followup6_sent", "followup7_sent"]      # reply-aware follow-ups (reply_core.py); appended at the END of dev_leads

PITCH = {   # key: (what we sell, what the buyer is working on). Always a complete engagement, with a paid discovery first, never a small task.
 "fde": ("forward-deployed AI engineering: we embed with your team, then design, build and deploy a production AI system inside your stack", "putting AI into production inside your own systems"),
 "agents_mcp": ("production AI agents, enterprise RAG and MCP integrations with security, permissions and monitoring", "an AI agent or knowledge assistant on top of your internal tools and data"),
 "data_pipeline": ("data pipelines (ETL), warehouses and AI-powered business intelligence", "reliable data pipelines and decision-ready dashboards"),
 "automation": ("end-to-end AI workflow automation and ERP/CRM integrations across departments", "automating cross-team workflows and system integrations"),
 "product_strategy": ("product strategy: discovery, 0-to-1 roadmap, MVP definition and fractional Head of Product leadership", "product strategy and getting the roadmap executed"),
 "saas_build": ("SaaS and custom application development, from product definition to production launch", "building and launching a product"),
 "ai_media": ("AI-powered content and video production systems for marketing teams", "producing campaign and content volume without growing headcount"),
 "white_label": ("a dedicated offshore engineering team for public-sector software delivery: you keep the client and the contract, we provide reliable build, integration and support capacity under your brand", "delivery capacity for your government and enterprise projects"),
}
# Catalit AI's seven services in three pillars (Build / Intelligence / Transform), in the wording of its site; new pitch keys map each lead to the matching service.
PITCH["custom_software"] = ("custom software development: software built around your processes", "software that fits how your business actually works")
PITCH["web_mobile"] = ("web and mobile apps: websites and apps your users enjoy", "a website or mobile app your users will enjoy")
PITCH["product_strategy"] = ("product strategy and go-to-market: planning, positioning and launch", "planning, positioning and launching a product")
PITCH["digital_transformation"] = ("digital transformation: modernizing your systems without disrupting operations", "modernizing legacy systems without disrupting operations")
PITCH["gov_tech"] = ("government and institutional technology: delivery aligned to formal procurement", "technology delivery under formal procurement")
PITCH["fde"] = ("AI and intelligent solutions: AI that works inside your existing systems", PITCH["fde"][1])
PITCH["agents_mcp"] = ("AI and intelligent solutions: production AI agents, RAG and MCP integrations that work inside your existing systems", PITCH["agents_mcp"][1])
PITCH["saas_build"] = ("product development (SaaS and MVPs): from first idea to a scalable product", "building and launching a SaaS product or MVP")
PITCH["tender_eoi"] = ("software, digital-platform and IT implementation services for public-sector clients", "this procurement")
PITCH["app_mvp"] = PITCH["saas_build"]; PITCH["support_bot"] = PITCH["agents_mcp"]; PITCH["website"] = PITCH["web_mobile"]
FU = ["Bumping this in case it got buried. Happy to send a short outline or jump on a quick call, whichever is easier.",
      "Following up once more. If it helps, I can send a one-page outline of how we'd approach {what}.",
      "A week on and still glad to help with {what}. Even a one-word 'later' works for me.",
      "Two weeks now. If priorities have shifted, no problem at all. If not, we could start with a short paid discovery to scope it properly.",
      "Last note from me on this. If {what} comes up later, you know where to find me. Thanks for your time.",
      # days 60 and 90 (threads that never replied): plain templates, no model. {first_name} / {at_company} are filled in; the opt-out line is plain.
      "Hi {first_name},\n\nA broader check-in{at_company}: are there any other projects or needs coming up where an extra pair of hands would help? Happy to share a relevant example.\n\nIf you would rather I did not write again, just reply stop and I won't write again.",
      "Hi {first_name},\n\nA final note, three months on. If any new projects or needs come up, with {what} or anything adjacent, I would be glad to help; otherwise I will leave it there.\n\nJust reply stop and I won't write again."]


def ident():
    import dev_email
    d = {k: os.environ.get(k, "").strip() for k in ("DEV_NAME", "DEV_COMPANY", "DEV_PORTFOLIO", "DEV_PHONE")}
    d["DEV_NAME"] = d["DEV_NAME"] or "Yatharth"; d["DEV_COMPANY"] = d["DEV_COMPANY"] or dev_email.CO; d["DEV_PORTFOLIO"] = d["DEV_PORTFOLIO"] or dev_email.SITE
    return d


def first_email(l, me):
    import dev_email
    return dev_email.build(l, me)


def fu_names(r):
    """Name and company for the plain follow-up templates; missing ones fall back to 'there' / nothing."""
    first = (r.get("name") or "").split()[0].title() if (r.get("name") or "").split() else "there"
    co = (r.get("company") or "").strip()
    return {"first_name": first, "at_company": f" at {co}" if co else ""}


def checkin_body(r, n, user, pw, me, style, what):
    """Body of soft-no check-in n for a dev lead, written from the whole thread in the recipient's country style."""
    import reply_core
    first = (r["name"] or "").split()[0].title() if r["name"] else ""
    since = reply_core._ts(r["first_sent"]) or (datetime.now(timezone.utc) - timedelta(days=70))
    thread = reply_core.fetch_thread(user, pw, r["email"], since) if os.getenv("OPENAI_API_KEY") else []
    their = next((x["text"] for x in reversed(thread) if x["who"] == "them"), "")
    sign = f"{reply_core.closing_for(r.get('country', ''))}\n{me['DEV_NAME']}" + (f"\n{me['DEV_PHONE']}" if me["DEV_PHONE"] else "")
    body, _ = reply_core.write_reply("checkin", their, first, sign, __import__("dev_email").CATALIT_FACTS, style, kind="checkin", step=n, what=what, dev=True,
                                     thread=thread, orig=(r["subject"], r["body"]), country=r.get("country", ""))
    return body


def run(spreadsheet):
    """Account order: job accounts first (only their spare quota, and only when no job email is waiting), then the dedicated 4th account (DEV_SENDERS).
    Job emails always have priority: this never uses a job account while any job email is still queued."""
    me = ident()
    if os.getenv("DEV_SEND", "false").lower() != "true":
        print("Dev outreach is OFF (set DEV_SEND=true and the DEV_SENDERS secret). Leads are still collected."); return
    ist0 = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30)
    istd = lambda ts: (mailer.parse_ts(ts) or ist0 - timedelta(1)) >= ist0
    fu_cols = mailer.FU_COLS
    pw, order = {}, []
    dev4 = []
    for pair in re.split(r"[;\n,]+", os.environ.get("DEV_SENDERS", "")):
        if ":" in pair:
            u, p = pair.split(":", 1); u = u.strip().strip("'\"").lower(); pw[u] = re.sub(r"[^A-Za-z0-9]", "", p); dev4.append(u)   # tolerate quotes / spaces / dashes pasted around an app password
    # job accounts: spare quota only
    jobs_left = {}
    try:
        jrows = mailer.load_log_rows(spreadsheet.worksheet(mailer.LOG_TAB))
        accts = mailer.senders()
        queued_jobs = sum(1 for r in jrows if r["status"] == "queued")
        used = {a["user"].lower(): 0 for a in accts}
        main = accts[0]["user"].lower()
        for r in jrows:
            u = (r.get("sender") or main).lower()
            used[u] = used.get(u, 0) + sum(1 for t in mailer.all_stamps(r) if istd(t))
        cap = int(os.getenv("DEV_JOB_ACCT_CAP") or "100")
        spare = int(os.getenv("DEV_JOB_ACCT_SPARE") or "60")               # per job mailbox per day: leaves the rest of its quota to job emails
        for a in accts:
            u = a["user"].lower()
            if u in dev4: continue
            pw[u] = a["pw"]
            jobs_left[u] = max(0, min(spare, cap - used.get(u, 0)))
        print(f"Job emails queued: {queued_jobs}; job-account spare quota today: {jobs_left or 'none (jobs have priority)'}")
    except Exception as e:
        print(f"[warn] could not read job log, using only the dedicated dev account: {e}")
    import suppression, reply_core, dev_email
    sup = suppression.load(spreadsheet)                                # permanent do-not-contact list (opt-outs)
    ws = spreadsheet.worksheet(TAB)
    if ws.col_count < len(HEADER):
        ws.resize(cols=len(HEADER))
    if len(ws.row_values(1)) < len(HEADER):
        ws.update(range_name="A1", values=[HEADER])
    vals = ws.get_all_values()
    rows = []
    for i, v in enumerate(vals[1:], start=2):
        r = dict(zip(HEADER, v + [""] * len(HEADER))); r["_row"] = i; r["_orig"] = tuple(r[h] for h in HEADER); rows.append(r)
    dev_cap = int(os.getenv("DEV_DAILY_MAX") or "40")                      # dedicated account's own daily cap
    allow = dict(jobs_left)
    import dev_email as _de
    from datetime import date as _date
    warm = _de.warm_cap((datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d"), os.getenv("DEV_WARMUP_START") or "2026-12-22", dev_cap)
    for u in dev4:                                                     # the Catalit mailbox is warmed up slowly after Gmail's suspicious-activity flag
        allow[u] = max(0, min(dev_cap, warm) - sum(1 for r in rows if (r["sender"] or "").lower() == u and r["first_sent"] and istd(r["first_sent"])))      # follow-ups are NOT counted against the new-email cap
        print(f"Catalit mailbox warm-up: today's cap {min(dev_cap, warm)} (ramp 5, 8, 12, 16, 20, 25, 30, 35, 40 from {os.getenv('DEV_WARMUP_START') or '2026-12-22'})")
    for r in rows:                                                       # dev emails already sent today from a job account use up its spare quota
        u = (r["sender"] or "").lower()
        if u in jobs_left:
            allow[u] = max(0, allow[u] - sum(1 for t in mailer.all_stamps(r) if istd(t)))
    print(f"Dev sender accounts configured (DEV_SENDERS): {len(dev4)}" + (f" -> {dev4[0].split('@')[0][:3]}***@{dev4[0].split('@')[1]}" if dev4 else " (none: dev mail uses job mailboxes as Catalit)"))
    _last = os.getenv("LAST_SENDER", "yatharthjain2002@gmail.com").strip().lower()
    _jobs = [u for u in jobs_left if u != _last] + ([_last] if _last in jobs_left else [])     # that mailbox is used last among the job mailboxes
    pool = [u for u in _jobs + dev4 if u in pw]                # the job mailboxes first (their spare quota, as Catalit), the Catalit mailbox last while it warms up
    svs, dead = {}, set()

    def conn(u):
        if u in dead: return None
        if u not in svs:
            try:
                sv = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()); sv.login(u, pw[u]); svs[u] = sv
            except Exception as e:
                print(f"[warn] dev sender {u.split('@')[0][:3]}*** cannot log in: {str(e)[:80]}"); dead.add(u); return None
        return svs[u]

    def stamp(r):
        from gspread.utils import rowcol_to_a1
        ws.update(range_name=f"A{r['_row']}:{rowcol_to_a1(r['_row'], len(HEADER))}", values=[[r[h] for h in HEADER]])
    try:                                                   # after the day-3 follow-up: read the reply (if any) before the next follow-up goes
        import reply_core
        n_tri = reply_core.triage_rows([r for r in rows if r["email"]], lambda r: r["email"],
                                       lambda r: bool(mailer.next_followup(r) or mailer.next_checkin(r)) and (r["sender"] or "").lower() in pw,
                                       lambda r: ((r["sender"] or "").lower(), pw.get((r["sender"] or "").lower(), "")))
        flagged = [r for r in rows if r.get("_suppress")]
        if flagged:
            suppression.add(spreadsheet, [(r["email"], "opt-out reply") for r in flagged], "dev follow-up triage")
            sup |= {r["email"].lower() for r in flagged}
        if n_tri:
            print(f"Dev reply triage: {n_tri} threads read before their next follow-up (opted out {len(flagged)})")
    except Exception as e:
        print(f"[warn] dev reply triage skipped ({type(e).__name__})")
    for u in {(r["sender"] or "").lower() for r in rows if r["status"] in mailer.ACTIVE} & set(pool):   # reply / bounce check per mailbox
        act = [{"to": r["email"], "status": r["status"], "first_sent": r["first_sent"], "_r": r} for r in rows if (r["sender"] or "").lower() == u and r["status"] in mailer.ACTIVE]
        mailer.check_replies([x for x in act if not x["_r"].get("_triaged")], mailer.ACTIVE, u, pw[u]); mailer.check_bounces(act, u, pw[u], spreadsheet)
        for a in act: a["_r"]["status"] = a["status"]
    first_cap = int(os.getenv("DEV_FIRST_DAILY") or "100")             # new (first) dev emails per IST day across all accounts; follow-ups are not counted
    first_left = first_cap - sum(1 for r in rows if r["first_sent"] and istd(r["first_sent"]))
    print(f"Dev first emails today: {first_cap - first_left} of {first_cap} (follow-ups not counted)")
    fu_cap = int(os.getenv("DEV_FU_PER_ACCT") or "12")                 # follow-ups may use at most this many sends a day per job mailbox, so they never crowd out new emails
    fu_today = {u: sum(1 for r in rows if (r["sender"] or "").lower() == u for c in fu_cols if r.get(c) and istd(r[c])) for u in jobs_left}
    fu_allow = {u: max(0, min(allow.get(u, 0), fu_cap - fu_today.get(u, 0))) for u in jobs_left}
    fu_cat = int(os.getenv("DEV_FU_CATALIT") or "10")                          # Catalit sends the new emails, so its follow-ups may use at most this many of its daily sends
    for u in dev4:
        fu_today[u] = sum(1 for r in rows if (r["sender"] or "").lower() == u for c in fu_cols if r.get(c) and istd(r[c]))
        fu_allow[u] = max(0, min(allow.get(u, 0), fu_cap if False else fu_cat - fu_today[u]))      # follow-ups already sent today from this mailbox count against its limit
    sent, sent_first = 0, 0
    def tier_of(r):
        try: return int(r.get("tier") or 3)
        except ValueError: return 3
    import workday
    weekend = workday.is_weekend() or workday.before_send_window()
    if weekend:
        print("Weekend or outside 08:00-21:00 IST: no dev emails are sent now; they go out in the next sending window.")
    order_rows = [] if weekend else sorted(rows, key=lambda r: (0 if r["status"] != "queued" else 1, dev_email.send_rank(r.get("source"), r.get("pitch")), tier_of(r)))     # follow-ups first, then new leads: tenders, community posts, funding news, stale jobs, hiring posts (in that order), then tier-1 markets first within each
    import emailverify
    ver = emailverify.Verifier(spreadsheet)                             # every first-email address is checked with its own mail server before it is used (nothing is sent)
    if order_rows and not weekend:
        _q = [r["email"] for r in order_rows if r["status"] == "queued" and r["email"]][:int(os.getenv("VERIFY_PREFETCH") or "250")]
        print(f"Dev address check: {ver.prefetch(_q)} new addresses verified ahead of sending")
    n_retry = 0
    for r in rows:                                                      # leads that "failed" only because the mail connection dropped were never really tried: send them again
        if r["status"].startswith("failed") and not r["first_sent"] and re.search(r"connect\(\) first|4\.4\.2|Timeout|Connection unexpectedly closed|Server not connected", r["status"], re.I):
            r["status"] = "queued"; n_retry += 1
    if n_retry: print(f"Dev leads re-queued after a dropped connection: {n_retry}")
    style_box = []                                                      # the style guide is loaded once, only when a check-in is due
    for r in order_rows:
        kind = None
        if r["email"] and r["email"].lower() in sup and r["status"] in ("queued", "sent", "followup1 sent", "followup2 sent", "followup3 sent", "followup4 sent", "followup5 sent", "followup6 sent", "no_roles_now", "replied"):
            r["status"] = "suppressed"; continue                         # never contact an opted-out address again
        if r["status"] == "queued" and r["email"]:
            if mailer.blocked_company(r["email"], r["company"], r["name"], r["signal"]): r["status"] = "skipped"; continue
            _ok, _why = __import__("emailcheck").check(r["email"])
            if not _ok: r["status"] = f"skipped (bad address: {_why})"; continue          # never sent: it would only bounce
            _g, _gw = ver.gate(r["email"], published=True)
            if not _g:
                if not _gw.startswith("unverified"): r["status"] = f"skipped (bad address: {_gw})"      # the server said the mailbox does not exist
                continue                                                                            # unverified (catch-all / no answer): stays queued, not sent while VERIFY_MODE is strict
            if not dev_email.fit(r): r["status"] = "skipped"; continue                 # not a real software / data / AI need (non-tech role, portal navigation text)
            if first_left <= 0: continue                                          # today's 100 new dev emails are done; follow-ups still go
            first_pool = dev4 if (dev4 and os.getenv("DEV_FIRST_ONLY_CATALIT", "yes").lower() == "yes") else pool       # new dev emails go out ONLY from the Catalit mailbox
            cands = [x for x in first_pool if allow.get(x, 0) > 0 and x not in dead]
            u = min(cands, key=lambda x: (2 if x in dev4 else 1 if x == _last else 0, -allow[x]), default=None)     # spread over the normal job mailboxes (most room first); LAST_SENDER, then Catalit, only after them
            subj, body = first_email(r, me); kind = "first"
            body = reply_core.localize(body, r.get("country", ""))        # greeting, closing and spelling of the recipient's country
            body = dev_email.fix_greeting(body, r.get("country", ""))
        else:
            nf = mailer.next_followup(r)
            ci = None if nf else mailer.next_checkin(r)                  # soft-no threads only: day 14 / 30 / 60 from first_sent
            if not nf and not ci: continue
            u = (r["sender"] or "").lower()
            if u not in allow or (u not in dev4 and allow[u] <= 0) or u in dead or fu_allow.get(u, 1) <= 0: continue   # follow-up waits for the account that sent the first email
            kind = nf[1] if nf else f"c{ci}"; what = PITCH.get(r["pitch"], PITCH["app_mvp"])[1]
        if not u: continue
        sv = conn(u)
        if not sv: continue
        if kind == "first":
            plain, html = dev_email.render(body); body = plain
            msg = dev_email.dress(mailer.compose(r["email"], subj, plain, sender=u), plain, html, u)
        elif isinstance(kind, str):                                      # soft-no check-in, written from the whole thread
            if not style_box:
                style_box.append(reply_core.load_style(spreadsheet)[0])
            plain, html = dev_email.render(checkin_body(r, int(kind[1]), u, pw[u], me, style_box[0], what) + "\n" + dev_email.company_link())
            msg = dev_email.dress(mailer.compose(r["email"], "Re: " + re.sub(r"^(re:\s*)+", "", r["subject"], flags=re.I), plain, reply_to_id=r["message_id"] or None, sender=u), plain, html, u)
        else:
            plain, html = dev_email.render(reply_core.follow_style(FU[kind - 1].format(what=what, **fu_names(r)) + (dev_email.followup_extra(r) if kind <= 5 else "") + f"\n\nThanks,\n{me['DEV_NAME']}\n{dev_email.company_link()}", r.get("country", ""), fu_names(r)["first_name"]))
            msg = dev_email.dress(mailer.compose(r["email"], "Re: " + r["subject"], plain, reply_to_id=r["message_id"] or None, sender=u), plain, html, u)
        try:
            __import__("blocklist").send(sv, msg)
        except (smtplib.SMTPServerDisconnected, ConnectionError, TimeoutError, OSError) as e:
            try: svs.pop(u, None) and sv.close()
            except Exception: pass
            sv = conn(u)                                                       # one reconnect, then try this lead again
            try:
                if not sv: raise e
                __import__("blocklist").send(sv, msg)
            except Exception as e2:
                print(f"[warn] dev sender {u.split('@')[0][:3]}*** connection dropped ({type(e2).__name__}); its leads stay queued"); dead.add(u); svs.pop(u, None); continue
        except Exception as e:
            r["status"] = f"failed: {e}"[:100]; stamp(r); continue
        sent += 1
        if kind == "first" or u not in dev4: allow[u] -= 1                      # Catalit: only new emails use its daily cap
        if u in fu_allow and kind != "first": fu_allow[u] -= 1
        if kind == "first":
            first_left -= 1; sent_first += 1
            r.update(status="sent", first_sent=mailer.now(), message_id=msg["Message-ID"], subject=subj, body=body, sender=u)
        elif isinstance(kind, str):
            reply_core.after_checkin(r, int(kind[1]))
        else:
            r["status"], r[fu_cols[kind - 1]] = f"followup{kind} sent", mailer.now()
            r["next_action"] = ""
        stamp(r)
        time.sleep(random.uniform(float(os.getenv("DEV_GAP_MIN") or "15"), float(os.getenv("DEV_GAP_MAX") or "45")))   # 15-45 s between sends: 40 sends fit in about 20 minutes (40-120 s timed the run out at 50)
        if sent_first >= int(os.getenv("DEV_MAX_PER_RUN") or "20") or sent >= int(os.getenv("DEV_MAX_TOTAL_PER_RUN") or "70"): break      # 20 new emails a run, 70 sends including follow-ups
    from gspread.utils import rowcol_to_a1
    changed = [r for r in rows if tuple(r[h] for h in HEADER) != r["_orig"]]
    for i in range(0, len(changed), 100):                              # one request per 100 changed rows (a row-by-row update took over 50 minutes and timed the run out)
        ws.batch_update([{"range": f"A{r['_row']}:{rowcol_to_a1(r['_row'], len(HEADER))}", "values": [[r[h] for h in HEADER]]} for r in changed[i:i + 100]], value_input_option="RAW")
    print(f"Dev leads rows updated: {len(changed)}")
    ver.flush(); ver.summary()
    for sv in svs.values():
        try: sv.quit()
        except Exception: pass
    print(f"Dev outreach: {sent} sent this run; accounts left today: " + ", ".join(f"{u.split('@')[0][:3]}*** {n}" for u, n in allow.items()))


if __name__ == "__main__":
    import tracker
    run(tracker.open_sheet().spreadsheet)
