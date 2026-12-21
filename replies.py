"""Reply engine for replies to OUR outreach (job applications in sent_log, dev outreach in dev_leads). Safe by default.

  REPLY_MODE=off     does nothing
  REPLY_MODE=draft   (default) classifies replies and writes proposed replies to the private sheet tab 'reply_drafts'. Sends NOTHING.
  REPLY_MODE=live    additionally sends replies, but ONLY for classes in REPLY_AUTO_CLASSES (default: ack, send_resume_again, confirm_interest),
                     only when the model is confident (>= 0.8) and the message touches no sensitive topic. Everything else stays a draft
                     or 'needs you'.

Scope: only mail that matches something we sent (a Message-ID we generated, or a recipient we wrote to) is read in full. Personal mail,
newsletters and anything else in the inbox is never opened. Bodies, subjects and addresses are never printed: logs carry counts only.

Hard stops (never auto-replied): bounces and robots (mailer-daemon, no-reply, Auto-Submitted, Precedence: bulk, List-Unsubscribe, out-of-office),
anything about pay, notice period, availability / interview times, offers, background checks, documents or legal terms, low confidence,
and anything not covered by profile.md / reply_profile. 'Not interested' stops the thread forever. One auto-reply per thread per 24 h,
REPLY_DAILY_MAX (20) per day.

  python replies.py        run once (the workflow replies.yml runs it every two hours)
"""
import os, re, smtplib, ssl, sys
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr

import reply_core as core

MODE = os.getenv("REPLY_MODE", "draft").strip().lower() or "draft"
AUTO = os.getenv("REPLY_AUTO_CLASSES", core.AUTO_OK_DEFAULT).strip() or core.AUTO_OK_DEFAULT
DAILY_MAX = core.env_int("REPLY_DAILY_MAX", 20)
LOOKBACK = core.env_int("REPLY_LOOKBACK_DAYS", 3)
SCAN_MAX = core.env_int("REPLY_SCAN_MAX", 600)          # inbox headers looked at per mailbox per run
DRAFT_TAB = "reply_drafts"
DRAFT_HEADER = ["received_at", "from", "subject", "class", "summary", "draft", "status", "incoming_id", "thread_id", "handled_at", "account", "reason",
                "their_reply", "we_sent_subject", "we_sent_body", "company", "kind"]       # the last five: the response itself and the email it answers, so the tab reads as a full conversation
PROFILE_TAB = "reply_profile"
LIVE_STATES = {"sent", "followup1 sent", "followup2 sent", "followup3 sent", "followup4 sent", "followup5 sent", "followup6 sent", "followup7 sent", "replied", "no_roles_now"}   # opted_out / suppressed are absent on purpose: never contacted again
LEGACY = {"not_interested"}      # the first version stopped these on any decline; they are re-read once under the opt_out / no_roles_now split
LEGACY_LOOKBACK = core.env_int("REPLY_LEGACY_LOOKBACK_DAYS", 14)
HEADER_FIELDS = "FROM SUBJECT DATE MESSAGE-ID IN-REPLY-TO REFERENCES AUTO-SUBMITTED PRECEDENCE LIST-UNSUBSCRIBE X-AUTOREPLY X-AUTORESPOND X-AUTO-RESPONSE-SUPPRESS"


# ---------- the decision for one matched message (pure: no network, no sheet) ----------
def handle(msg, target, mode=MODE, auto_classes=AUTO, ask=None, now=None):
    """msg: parsed message (reply_core.parse_message). target: {'kind': 'job'|'dev', 'row', 'signoff', 'facts', 'style', 'first_name',
       'thread' (whole conversation), 'orig' (subject, body of our first email), 'country'}. Returns a plan:
       {action, reason, intent, summary, class, status, draft, attach_resume, suppress, row_update{...}}  (nothing is sent here)"""
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime(core.STAMP)
    automated = core.is_automated(msg["headers"], msg["from"], msg["subject"])
    c = core.classify(msg["text"], msg["subject"], automated, ask)
    c["sensitive"] = sorted(set(c.get("sensitive") or []) | set(core.sensitive_tags(f"{msg['subject']}\n{msg['text']}")))
    if target["kind"] == "dev" and c["intent"] in ("send_resume_again", "confirm_interest"):
        c["intent"], c["confidence"] = "asks_question", min(float(c.get("confidence") or 0), 0.5)     # a dev client asking for a 'resume' is not routine
    action, reason = core.decide(c, mode, auto_classes, automated)
    ans_plan = None
    if action == "escalate" and not automated and target["kind"] == "job" and c["intent"] not in ("offer_or_negotiation",):
        import reply_answers
        ans_plan = reply_answers.plan(f"{msg['subject']}\n{msg['text']}", c.get("sensitive"), target.get("answers", {}))
        if ans_plan and "sentences" in ans_plan:
            greet = core.greeting_for(target.get("country", ""), target.get("first_name", ""))
            body = core.spell(reply_answers.compose(ans_plan["sentences"], greet, target["signoff"]), target.get("country", ""))
            act = "auto" if mode == "live" else "draft"
            plan = {"action": act, "reason": "answered from known facts", "intent": c["intent"], "summary": c["summary"] + " (answered from your known answers)", "class": core.fu_class(c["intent"]),
                    "draft": body, "attach_resume": False, "status": "send now" if act == "auto" else "draft", "suppress": False,
                    "row": {"reply_class": core.fu_class(c["intent"]), "reply_at": stamp, "status": "replied", "next_action": "engine"}}
            return plan
    if target["kind"] == "dev" and action == "auto" and c["intent"] != "ack":
        action, reason = "draft", "dev threads: only acknowledgements are auto-sent"
    needs = (ans_plan or {}).get("needs") or []
    if needs:
        action, reason = "escalate", "waiting for your answer: " + ",".join(ans_plan["topics"])
    plan = {"action": action, "reason": reason, "needs": needs, "intent": c["intent"], "summary": c["summary"], "class": core.fu_class(c["intent"]),
            "draft": "", "attach_resume": False, "status": "", "suppress": False, "row": {"reply_class": core.fu_class(c["intent"]), "reply_at": stamp}}
    if action == "ignore":
        plan["status"] = "ignored (automatic)"
        if core.looks_like_ooo(msg["subject"], msg["text"]):
            plan["row"]["next_action"] = "postpone:" + core.postpone_date(c.get("return_date"), now.date())
        return plan
    if action == "stop_forever":                      # an opt-out, or a 'no' that could mean stop: never contact again, listed in the `suppressed` tab
        amb = bool(c.get("ambiguous"))
        plan["status"] = "needs you (stopped: unclear no)" if amb else "opted out"
        plan["suppress"] = True
        plan["row"].update(status="opted_out", next_action="stop_forever" + (" (needs you)" if amb else ""))
        return plan
    if action == "checkin":                           # a polite no: keep in touch slowly (day 14, 30, 60 from first_sent), then stop
        first_sent = target["row"].get("first_sent", "")
        plan["status"] = "soft no (check-ins scheduled)"
        plan["row"].update(status="no_roles_now", next_action=core.checkin_state(first_sent, now))
        return plan
    if action == "postpone":
        plan["status"] = "postponed"
        plan["row"]["next_action"] = "postpone:" + core.postpone_date(c.get("return_date"), now.date())
        return plan
    # a person wrote and something has to be answered: write the reply from the whole thread (draft or live); the thread stays 'replied' so no follow-up goes out
    use_model = action in ("draft", "auto")           # a sensitive / unsure message only gets the fixed holding reply
    body, used_model = core.write_reply(c["intent"] if use_model else "other", msg["text"], target.get("first_name", ""),
                                        target["signoff"], target["facts"], target.get("style", ""), ask if use_model else None, thread=target.get("thread"),
                                        orig=target.get("orig", ("", "")), country=target.get("country", ""), model=use_model)
    plan["draft"] = body
    plan["attach_resume"] = c["intent"] == "send_resume_again" and action in ("auto", "draft") and target["kind"] == "job"
    plan["status"] = {"auto": "send now", "draft": "draft", "escalate": "needs you" + (" (waiting for your answer)" if needs else "")}[action]
    plan["row"].update(status="replied", next_action="needs you" if action == "escalate" else "engine")
    return plan


# ---------- sheet helpers ----------
def _tab(sp, name, header):
    try:
        ws = sp.worksheet(name)
    except Exception:
        ws = sp.add_worksheet(name, 3000, len(header)); ws.update(range_name="A1", values=[header]); ws.freeze(rows=1)
        return ws
    try:                                                          # an older tab with fewer columns gets the new headings added
        have = ws.row_values(1)
        if len(have) < len(header) and have == header[:len(have)]:
            if ws.col_count < len(header): ws.resize(cols=len(header))
            ws.update(range_name="A1", values=[header])
    except Exception:
        pass
    return ws


def load_style(sp):
    """(style guide text, facts he has stated in past replies) from the private reply_profile tab."""
    try:
        rows = sp.worksheet(PROFILE_TAB).get_all_values()[1:]
    except Exception:
        return "", ""
    style = "\n".join(f"{r[1]}: {r[2]}" for r in rows if len(r) > 2 and r[1] != "stated_facts")
    facts = "\n".join(r[2] for r in rows if len(r) > 2 and r[1] == "stated_facts")
    return style, facts


def _first_name(row, kind):
    import mailer
    if kind == "dev":
        n = (row.get("name") or "").split()
        return n[0].title() if n else ""
    g = mailer.greeting_name(row.get("author", ""), row.get("to", ""))
    return "" if g.lower() in ("there", "team", "hiring team", "") else g


def core_dev_facts():
    import dev_email
    return dev_email.CATALIT_FACTS


def targets(sp):
    """Every thread we started: [{'kind','row','addr','account','msgid','first_sent', ...}] plus the writers' context."""
    import mailer, dev_send
    out = []
    try:
        job_ws = sp.worksheet(mailer.LOG_TAB)
        jobs = mailer.load_log_rows(job_ws)
    except Exception:
        job_ws, jobs = None, []
    primary = mailer.senders()[0]["user"].lower()
    for r in jobs:
        if r["status"] in LIVE_STATES | LEGACY and r["first_sent"]:
            out.append({"kind": "job", "row": r, "addr": r["to"].lower(), "account": (r.get("sender") or primary).lower(), "msgid": r["message_id"], "legacy": r["status"] in LEGACY})
    dev_ws, dev_rows = None, []
    try:
        dev_ws = sp.worksheet(dev_send.TAB)
        for i, v in enumerate(dev_ws.get_all_values()[1:], start=2):
            r = dict(zip(dev_send.HEADER, v + [""] * len(dev_send.HEADER))); r["_row"] = i; r["_orig"] = tuple(r[h] for h in dev_send.HEADER); dev_rows.append(r)
    except Exception:
        pass
    for r in dev_rows:
        if r["status"] in LIVE_STATES | LEGACY and r["first_sent"] and r["email"]:
            out.append({"kind": "dev", "row": r, "addr": r["email"].lower(), "account": (r.get("sender") or "").lower(), "msgid": r["message_id"], "legacy": r["status"] in LEGACY})
    return out, job_ws, jobs, dev_ws, dev_rows


def mailboxes():
    import mailer
    box = {a["user"].lower(): a["pw"] for a in mailer.senders()}
    for pair in re.split(r"[;\n,]+", os.environ.get("DEV_SENDERS", "")):
        if ":" in pair:
            u, p = pair.split(":", 1); box[u.strip().lower()] = p.strip().replace(" ", "")
    return box


def scan(user, pw, by_addr, by_msgid, since):
    """Headers of the last LOOKBACK days; returns [(target, uid)] for mail that matches a thread of ours. Nothing else is read or kept."""
    m = core.connect(user, pw)
    found, seen = [], 0
    try:
        typ, data = m.uid("SEARCH", None, f"(SINCE {since.strftime('%d-%b-%Y')})")
        nums = data[0].split()[-SCAN_MAX:] if typ == "OK" and data and data[0] else []
        for i in range(0, len(nums), 200):                      # headers are fetched 200 messages per request (one request each is far too slow)
            t, d = m.uid("FETCH", b",".join(nums[i:i + 200]), f"(UID BODY.PEEK[HEADER.FIELDS ({HEADER_FIELDS})])")
            if t != "OK":
                continue
            for part in d or []:
                if not isinstance(part, tuple):
                    continue
                um = re.search(rb"UID (\d+)", part[0])
                if not um:
                    continue
                seen += 1
                h = core.parse_message(part[1] + b"\r\n")
                ids = set(re.findall(r"<[^>]+>", f"{h['in_reply_to']} {h['references']}"))
                tgt = next((by_msgid[x] for x in ids if x in by_msgid), None) or by_addr.get(h["from"])
                if tgt and h["from"] != user and tgt["account"] in (user, ""):
                    found.append((tgt, um.group(1), h["message_id"]))
    finally:
        try: m.logout()
        except Exception: pass
    return found, seen


def fetch_full(user, pw, num):
    m = core.connect(user, pw)
    try:
        t, d = m.uid("FETCH", num, "(BODY.PEEK[])")
        return core.parse_message(d[0][1]) if t == "OK" and d and d[0] else None
    finally:
        try: m.logout()
        except Exception: pass


def send(plan, msg, target, user, pw, resume):
    import mailer
    subj = "Re: " + re.sub(r"^(re:\s*)+", "", msg["subject"], flags=re.I)
    out = mailer.compose(msg["from"], subj, plan["draft"], resume if plan["attach_resume"] else None, reply_to_id=msg["message_id"], sender=user)
    refs = f"{msg['references']} {msg['message_id']}".strip()
    out.replace_header("References", refs)
    sv = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context())
    try:
        sv.login(user, pw); __import__("blocklist").send(sv, out)
    finally:
        try: sv.quit()
        except Exception: pass


def run(sp):
    import mailer, dev_send, suppression
    if MODE == "off":
        print("Reply engine is OFF (REPLY_MODE=off)."); return
    if MODE not in ("draft", "live"):
        print(f"Unknown REPLY_MODE={MODE!r}: running as draft")
    mode = "live" if MODE == "live" else "draft"
    import workday
    if workday.is_weekend():
        print("Weekend (Saturday / Sunday IST): the reply engine sends nothing; replies are handled from Monday."); return
    if workday.before_send_window():
        print("Outside 08:00-21:00 IST: the reply engine sends nothing now."); return
    now = datetime.now(timezone.utc)
    tgts, job_ws, jobs, dev_ws, dev_rows = targets(sp)
    drafts_ws = _tab(sp, DRAFT_TAB, DRAFT_HEADER)
    dvals = drafts_ws.get_all_values()[1:]
    import reply_answers
    answers_now = reply_answers.known(sp)
    def _waiting_answered(r):          # a reply that waited for an answer you have since given is read again
        m = re.search(r"waiting for your answer: ([a-z_,]+)", r[11] if len(r) > 11 else "")
        return bool(m and r[6].startswith("needs you") and all(t in answers_now for t in m.group(1).split(",")))
    done_ids = {r[7] for r in dvals if len(r) > 7 and not _waiting_answered(r)}
    day0 = (now + timedelta(hours=5, minutes=30)).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30)
    sent_today = sum(1 for r in dvals if len(r) > 9 and r[6].startswith("sent") and (core._ts(r[9]) or now - timedelta(days=9)) >= day0)
    recent_threads = {r[8] for r in dvals if len(r) > 9 and r[6].startswith("sent") and (core._ts(r[9]) or now - timedelta(days=9)) > now - timedelta(hours=24)}
    style, stated = load_style(sp)
    prof = mailer.profile()
    resume = os.getenv("RESUME_PATH", "resume.pdf")
    meta = core.thread_meta(sp)
    sup = suppression.load(sp)
    boxes = mailboxes()
    print(f"Reply engine: mode={mode}, {len(tgts)} threads of ours, {len(boxes)} mailbox(es)")
    new_rows, to_suppress, ask_user = [], [], {}
    stats = {"matched": 0, "ignored": 0, "opted out": 0, "soft no": 0, "postponed": 0, "draft": 0, "needs you": 0, "sent": 0}
    by_acct = {}
    for t in tgts:
        by_acct.setdefault(t["account"] or next(iter(boxes), ""), []).append(t)
    for user, ts in by_acct.items():
        if user not in boxes:
            continue
        found = []
        for legacy, look in ((False, LOOKBACK), (True, LEGACY_LOOKBACK)):
            part = [t for t in ts if bool(t.get("legacy")) == legacy]
            if not part:
                continue
            try:
                f, seen = scan(user, boxes[user], {t["addr"]: t for t in part}, {t["msgid"]: t for t in part if t["msgid"]}, now - timedelta(days=look))
            except Exception as e:
                print(f"[warn] mailbox scan failed ({type(e).__name__})"); continue
            found += [(t, n, m_, legacy) for t, n, m_ in f]
            print(f"mailbox {user.split('@')[0][:3]}***: {seen} recent messages looked at, {len(f)} belong to {'legacy ' if legacy else ''}threads of ours")
        for tgt, num, mid, legacy in found:
            if mid in done_ids and not legacy:
                continue
            if legacy and tgt["row"]["status"] not in LEGACY:
                continue                                           # a newer message of this thread already re-classified it
            if tgt["addr"] in sup:
                continue
            try:
                msg = fetch_full(user, boxes[user], num)
            except Exception as e:
                print(f"[warn] fetch failed ({type(e).__name__})"); continue
            first_sent = core._ts(tgt["row"].get("first_sent")) or now - timedelta(days=LOOKBACK)
            if not msg or msg["date"] < first_sent:
                continue
            stats["matched"] += 1
            row = tgt["row"]
            if tgt["kind"] == "job":
                country = meta.get(row.get("post_url", ""), ("", ""))[0]
                identity = f"{prof['my_name']}\n{prof['my_phone']}\n{prof['my_linkedin']}"
            else:
                me = dev_send.ident(); country = row.get("country", "")
                identity = f"{me['DEV_NAME']}" + (f"\n{me['DEV_PHONE']}" if me["DEV_PHONE"] else "")
            facts = (core_dev_facts() if tgt["kind"] == "dev" else mailer.CANDIDATE_FACTS) + ("\nSTATED BY YATHARTH IN PAST REPLIES:\n" + stated if stated else "")
            ctx = dict(tgt, answers=answers_now, first_name=_first_name(row, tgt["kind"]), signoff=f"{core.closing_for(country)}\n{identity}", facts=facts, style=style, country=country,
                       orig=(row.get("subject", ""), row.get("body", "")),
                       thread=(lambda t=tgt, c=boxes[user], fs=first_sent: core.fetch_thread(user, c, t["addr"], fs)))
            plan = handle(msg, ctx, mode)
            thread = tgt["msgid"] or tgt["addr"]
            action, status = plan["action"], plan["status"]
            if action == "auto":
                if sent_today >= DAILY_MAX:
                    action, status = "draft", "draft (daily cap reached)"
                elif thread in recent_threads:
                    action, status = "draft", "draft (already replied in the last 24h)"
                else:
                    try:
                        send(plan, msg, tgt, user, boxes[user], resume)
                        action = status = "sent (auto)"; sent_today += 1; recent_threads.add(thread); stats["sent"] += 1
                    except Exception as e:
                        action, status = "draft", f"draft (send failed: {type(e).__name__})"
            row.update(plan["row"])
            if plan.get("needs"):
                for q in plan["needs"]: ask_user.setdefault(q, set()).add((row.get("company") or "a recruiter")[:40])
            if plan["suppress"]:
                to_suppress.append((msg["from"], plan["reason"])); sup.add(msg["from"])
            key = {"ignore": "ignored", "stop_forever": "opted out", "checkin": "soft no", "postpone": "postponed"}.get(plan["action"]) or ("needs you" if plan["action"] == "escalate" else "draft")
            if plan["action"] == "stop_forever" and "needs you" in plan["status"]:
                key = "needs you"
            if status.startswith("sent"):
                key = None
            if key:
                stats[key] += 1
            new_rows.append([msg["date"].strftime(core.STAMP), msg["from"], msg["subject"][:120], plan["class"], plan["summary"], plan["draft"], status,
                             mid, thread, now.strftime(core.STAMP), user, plan["reason"],
                             core.strip_quotes(msg.get("text", ""))[:3000], (row.get("subject") or "")[:150], (row.get("body") or "")[:600],
                             (row.get("company") or "")[:60], tgt["kind"]])
            done_ids.add(mid)
    if ask_user:
        try:
            import tg_questions
            print(f"Reply engine: {tg_questions.register(sp, ask_user)} new question(s) sent to you on Telegram (the replies wait for your answer)")
        except Exception as e:
            print(f"[warn] could not ask on Telegram ({type(e).__name__}); the questions are in the reply_drafts tab")
    if to_suppress:
        suppression.add(sp, to_suppress, "reply engine")
    if new_rows:
        drafts_ws.append_rows(new_rows, value_input_option="RAW")
    if job_ws is not None and jobs:
        mailer.save_log(job_ws, jobs)
    if dev_ws is not None:
        from gspread.utils import rowcol_to_a1
        for r in dev_rows:
            if tuple(r[h] for h in dev_send.HEADER) != r["_orig"]:
                dev_ws.update(range_name=f"A{r['_row']}:{rowcol_to_a1(r['_row'], len(dev_send.HEADER))}", values=[[r[h] for h in dev_send.HEADER]])
    print("Reply engine done: " + ", ".join(f"{k} {v}" for k, v in stats.items()) + (" (draft mode: nothing was sent)" if mode == "draft" else ""))


if __name__ == "__main__":
    import json
    import gspread
    from google.oauth2.service_account import Credentials
    creds = Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]), scopes=["https://www.googleapis.com/auth/spreadsheets"])
    run(gspread.authorize(creds).open_by_key(os.environ["GOOGLE_SHEET_ID"]))
