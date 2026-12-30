"""Unit tests for reply handling, soft-no check-ins, thread-aware writing, country style and suppression.
Synthetic emails only: no network, no sheet, nothing is sent.      python -m unittest discover -s tests -v"""
import os, sys, unittest
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("OPENAI_API_KEY", None)
os.environ.update(SMTP_USER="me@x.com", SMTP_APP_PASSWORD="pw", MY_NAME="Yatharth Jain", MY_PHONE="+91 1", MY_LINKEDIN="in/y", TARGET_ROLE="Product Manager")
import reply_core as core, replies, suppression

NOW = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)


def msg(text, subject="Re: Application", frm="hr@acme.com", headers=None):
    return {"from": frm, "subject": subject, "text": text, "date": NOW, "message_id": "<in1@acme.com>", "in_reply_to": "<out1@x>", "references": "<out1@x>", "headers": headers or {}}


JOB = {"kind": "job", "row": {"first_sent": "2026-12-15 09:00", "status": "sent"}, "first_name": "Priya", "signoff": "Best regards,\nYatharth", "facts": "Lokal revenue up 20x in 12 months. 23+ A/B tests.", "style": ""}
DEV = dict(JOB, kind="dev")


def ask_with(intent, conf=0.95, date="", risk=0.0):
    return lambda s, u, **k: {"intent": intent, "confidence": conf, "return_date": date, "summary": "x", "opt_out_risk": risk}


# ================= policy table =================
class Policy(unittest.TestCase):
    def d(self, intent, conf=0.95, tags=(), mode="live", auto=core.AUTO_OK_DEFAULT, automated=False, amb=False):
        return core.decide({"intent": intent, "confidence": conf, "sensitive": list(tags), "ambiguous": amb}, mode, auto, automated)[0]

    def test_table(self):
        self.assertEqual(self.d("ack"), "auto")
        self.assertEqual(self.d("send_resume_again"), "auto")
        self.assertEqual(self.d("confirm_interest"), "auto")
        self.assertEqual(self.d("ack", mode="draft"), "draft")
        self.assertEqual(self.d("ack", auto="send_resume_again"), "draft")
        self.assertEqual(self.d("ack", conf=0.79), "escalate")
        self.assertEqual(self.d("ack", tags=["salary"]), "escalate")
        for t in core.SENSITIVE_RES:
            self.assertEqual(self.d("send_resume_again", tags=[t]), "escalate", t)
        for i in ("asks_question", "schedule_call", "offer_or_negotiation", "other"):
            self.assertEqual(self.d(i), "escalate", i)
        self.assertEqual(self.d("opt_out"), "stop_forever")
        self.assertEqual(self.d("no_roles_now"), "checkin")
        self.assertEqual(self.d("ooo_or_later"), "postpone")
        self.assertEqual(self.d("auto_reply"), "ignore")
        self.assertEqual(self.d("ack", automated=True), "ignore")
        self.assertEqual(core.decide({"intent": "opt_out", "ambiguous": True})[1], "ambiguous: needs you")

    def test_automated_headers(self):
        self.assertTrue(core.is_automated({}, "mailer-daemon@googlemail.com"))
        self.assertTrue(core.is_automated({}, "no-reply@acme.com"))
        self.assertTrue(core.is_automated({"Auto-Submitted": "auto-replied"}, "a@b.com"))
        self.assertTrue(core.is_automated({"Precedence": "bulk"}, "a@b.com"))
        self.assertTrue(core.is_automated({"List-Unsubscribe": "<mailto:x>"}, "a@b.com"))
        self.assertTrue(core.is_automated({"X-Autoreply": "yes"}, "a@b.com"))
        self.assertFalse(core.is_automated({"Auto-Submitted": "no"}, "priya@acme.com"))

    def test_sensitive_regex_net(self):
        for t, tag in [("What is your expected CTC?", "salary"), ("What's your notice period?", "notice_period"), ("Are you available tomorrow at 4pm?", "availability"),
                       ("We would like to make you an offer", "offer"), ("Please share your Aadhaar and PAN card", "documents"), ("Please sign the NDA", "legal"),
                       ("We will run a background verification", "background_check")]:
            self.assertIn(tag, core.sensitive_tags(t), t)
        self.assertEqual(core.sensitive_tags("Thanks, we received your application."), [])

    def test_dates(self):
        today = NOW.date()
        self.assertEqual(core.parse_return_date("I will be back on 5 January 2027", today), "2027-01-05")
        self.assertEqual(core.parse_return_date("Back Jan 8", today), "2027-01-08")
        self.assertEqual(core.parse_return_date("out until 2027-01-10", today), "2027-01-10")
        self.assertEqual(core.parse_return_date("no date here", today), "")
        self.assertEqual(core.postpone_date("2027-01-05", today), "2027-01-06")
        self.assertEqual(core.postpone_date("", today), (today + timedelta(days=14)).isoformat())
        self.assertEqual(core.postpone_date("2020-01-01", today), (today + timedelta(days=14)).isoformat())


# ================= (2) opt_out vs no_roles_now =================
class SoftNo(unittest.TestCase):
    def h(self, text, subject=""):
        return core.heuristic_classify(text, subject)

    def test_explicit_opt_outs(self):
        for t in ("Please remove me from your list.", "Unsubscribe", "Stop emailing me.", "stop", "Do not contact us again.", "This is spam, I will report you.",
                  "Our lawyer will be in touch about GDPR.", "How did you get my email? Leave me alone.", "You idiot, stop this scam."):
            r = self.h(t); self.assertEqual(r["intent"], "opt_out", t); self.assertFalse(r["ambiguous"], t)

    def test_polite_nos_are_soft(self):
        for t in ("We have no openings at the moment, but we will keep your CV on file.", "Thanks for applying. The position has been filled.",
                  "We are not hiring right now.", "Unfortunately this is not a good fit at this time.", "No suitable roles currently; we'll reach out if something comes up.",
                  "There is a hiring freeze until Q3."):
            self.assertEqual(self.h(t)["intent"], "no_roles_now", t)

    def test_unclear_no_is_a_stop_and_needs_you(self):
        for t in ("Not interested.", "No thanks.", "No."):
            r = self.h(t); self.assertEqual((r["intent"], r["ambiguous"]), ("opt_out", True), t)

    def test_opt_out_wins_over_soft_wording(self):
        r = self.h("We have no openings. Please do not contact us again.")
        self.assertEqual((r["intent"], r["ambiguous"]), ("opt_out", False))

    def test_model_cannot_soften_an_explicit_opt_out(self):
        r = core.classify("Please unsubscribe me.", "", False, ask_with("no_roles_now", 0.95))
        self.assertEqual((r["intent"], r["ambiguous"]), ("opt_out", False))

    def test_model_no_roles_with_risk_becomes_ambiguous_stop(self):
        r = core.classify("We'll pass for now.", "", False, ask_with("no_roles_now", 0.9, risk=0.5))
        self.assertEqual((r["intent"], r["ambiguous"]), ("opt_out", True))
        r = core.classify("We'll pass for now.", "", False, ask_with("no_roles_now", 0.6))
        self.assertEqual((r["intent"], r["ambiguous"]), ("opt_out", True))
        r = core.classify("No openings now, keep in touch.", "", False, ask_with("no_roles_now", 0.9, risk=0.05))
        self.assertEqual((r["intent"], r["ambiguous"]), ("no_roles_now", False))

    def test_handle_actions(self):
        p = replies.handle(msg("Please unsubscribe me."), JOB, "live", ask=ask_with("opt_out"), now=NOW)
        self.assertEqual((p["action"], p["suppress"], p["row"]["status"], p["draft"]), ("stop_forever", True, "opted_out", ""))
        self.assertEqual(p["row"]["next_action"], "stop_forever"); self.assertEqual(p["status"], "opted out")
        p = replies.handle(msg("Not interested."), JOB, "live", ask=ask_with("other", 0.4), now=NOW)
        self.assertEqual((p["action"], p["suppress"]), ("stop_forever", True)); self.assertIn("needs you", p["status"]); self.assertIn("needs you", p["row"]["next_action"])
        p = replies.handle(msg("No openings at present, we will keep your CV."), JOB, "live", ask=ask_with("no_roles_now", 0.9), now=NOW)
        self.assertEqual((p["action"], p["suppress"], p["row"]["status"], p["draft"]), ("checkin", False, "no_roles_now", ""))
        self.assertEqual(p["row"]["next_action"], "checkin:1")                         # first_sent 15 Dec, today 20 Dec -> day 14 is ahead


class Schedule(unittest.TestCase):
    def test_exact_days_from_first_sent(self):
        self.assertEqual(core.CHECKIN_DAYS, (14, 30, 60))
        fs = "2026-12-01 09:00"
        for today, want in [("2026-12-01", "checkin:1"), ("2026-12-14", "checkin:1"), ("2026-12-15", "checkin:2"), ("2026-12-30", "checkin:2"), ("2026-12-31", "checkin:3"),
                            ("2027-01-29", "checkin:3"), ("2027-01-30", "done"), ("2027-03-01", "done")]:
            self.assertEqual(core.checkin_state(fs, datetime.fromisoformat(today + "T10:00:00+00:00")), want, today)

    def test_due_only_on_the_exact_day_and_only_for_soft_no(self):
        fs = "2026-12-01 09:00"
        row = lambda **k: dict({"status": "no_roles_now", "first_sent": fs, "next_action": "checkin:1"}, **k)
        d = lambda iso: datetime.fromisoformat(iso + "T10:00:00+00:00")
        self.assertIsNone(core.checkin_due(row(), d("2026-12-14")))
        self.assertEqual(core.checkin_due(row(), d("2026-12-15")), 1)
        self.assertIsNone(core.checkin_due(row(next_action="checkin:2"), d("2026-12-30")))
        self.assertEqual(core.checkin_due(row(next_action="checkin:2"), d("2026-12-31")), 2)
        self.assertEqual(core.checkin_due(row(next_action="checkin:3"), d("2027-01-30")), 3)
        self.assertIsNone(core.checkin_due(row(next_action="done"), d("2027-06-01")))
        self.assertIsNone(core.checkin_due(row(status="followup2 sent"), d("2027-06-01")))          # a thread with no reply never gets a check-in

    def test_country_follow_up_gaps_never_shift_checkins(self):
        import country_profiles as cp
        self.assertNotEqual(cp.profile_for("India")["followup_days"], [14, 30, 60])
        for c in ("Germany", "United States", "Japan", "UAE", ""):
            self.assertEqual(core.CHECKIN_DAYS, (14, 30, 60), c)

    def test_after_checkin_walks_to_done(self):
        r = {"status": "no_roles_now", "next_action": "checkin:1", "checkin_log": ""}
        for n, nxt in ((1, "checkin:2"), (2, "checkin:3"), (3, "done")):
            core.after_checkin(r, n, NOW); self.assertEqual(r["next_action"], nxt)
        self.assertEqual(len(core.checkin_stamps(r)), 3)

    def test_reply_rows_transitions(self):
        row = lambda: {"status": "followup2 sent", "first_sent": "2026-12-01 09:00", "next_action": ""}
        c = lambda intent, **k: dict({"intent": intent, "confidence": .9, "return_date": "", "ambiguous": False}, **k)
        r = row(); core.apply_reply_to_row(r, c("no_roles_now"), NOW)             # day 19 -> next is day 30
        self.assertEqual((r["status"], r["next_action"]), ("no_roles_now", "checkin:2"))
        r = row(); core.apply_reply_to_row(r, c("opt_out"), NOW)
        self.assertEqual((r["status"], r["next_action"], r["_suppress"]), ("opted_out", "stop_forever", True))
        r = row(); core.apply_reply_to_row(r, c("opt_out", ambiguous=True), NOW)
        self.assertEqual(r["next_action"], "stop_forever (needs you)")
        r = {"status": "no_roles_now", "first_sent": "2026-12-01 09:00", "next_action": "checkin:2"}
        core.apply_reply_to_row(r, c("ooo_or_later"), NOW); self.assertEqual(r["next_action"], "checkin:2")      # an out-of-office does not disturb the soft-no schedule
        core.apply_reply_to_row(r, c("auto_reply"), NOW); self.assertEqual(r["next_action"], "checkin:2")
        core.apply_reply_to_row(r, c("asks_question"), NOW); self.assertEqual((r["status"], r["next_action"]), ("replied", "engine"))
        r = {"status": "followup3 sent", "first_sent": "2026-10-01 09:00", "next_action": ""}                   # replied 'no roles' only on day 80: nothing left to send
        core.apply_reply_to_row(r, c("no_roles_now"), NOW); self.assertEqual(r["next_action"], "done")


# ================= follow-up behaviour =================
class Handle(unittest.TestCase):
    def test_ack_draft_vs_live(self):
        m = msg("Thank you, noted.")
        p = replies.handle(m, JOB, "draft", ask=ask_with("ack"), now=NOW)
        self.assertEqual((p["action"], p["status"]), ("draft", "draft"))
        p = replies.handle(m, JOB, "live", ask=ask_with("ack"), now=NOW)
        self.assertEqual((p["action"], p["status"]), ("auto", "send now"))
        self.assertTrue(p["draft"].startswith("Hello Priya,"))                           # default (India-style) greeting
        self.assertEqual(p["row"]["status"], "replied")

    def test_salary_is_escalated_even_if_model_says_ack(self):
        p = replies.handle(msg("Thanks for applying. Are you available for a call tomorrow at 4pm?"), JOB, "live", ask=ask_with("ack"), now=NOW)
        self.assertEqual((p["action"], p["status"]), ("escalate", "needs you (waiting for your answer)"))      # we do not know the answers yet: ask once
        self.assertEqual(p["row"]["next_action"], "needs you")
        self.assertIn("I will confirm and get back to you", p["draft"])
        self.assertEqual(p["needs"], ["When are you free for a call (days / times, IST)?"])

    def test_known_answers_are_used_without_you(self):
        q = msg("Thanks for applying. What is your expected CTC and notice period? Are you available for a call tomorrow at 4pm?")
        j = dict(JOB, answers={"expected_ctc": "20 LPA", "notice_period": "30 days", "availability": "I am free on weekdays after 6 pm IST."})
        p = replies.handle(q, j, "live", ask=ask_with("ack"), now=NOW)
        self.assertEqual((p["action"], p["status"]), ("auto", "send now"))
        self.assertIn("My notice period is 30 days.", p["draft"]); self.assertIn("My expected CTC is 20 LPA.", p["draft"]); self.assertIn("weekdays after 6 pm IST", p["draft"])
        p = replies.handle(msg("What is your notice period and expected CTC?"), JOB, "live", ask=ask_with("ack"), now=NOW)       # known from your profile settings
        self.assertEqual(p["action"], "auto"); self.assertIn("notice period is", p["draft"])
        p = replies.handle(msg("Please fill this Google form: https://forms.gle/x and share your notice period"), j, "live", ask=ask_with("ack"), now=NOW)
        self.assertEqual(p["action"], "escalate")                                                              # a form always needs you

    def test_ooo_postpones_to_stated_date(self):
        p = replies.handle(msg("I am out of office until 5 January 2027.", "Automatic reply: Application", headers={"Auto-Submitted": "auto-replied"}), JOB, "live", ask=ask_with("ooo_or_later", date="2027-01-05"), now=NOW)
        self.assertEqual(p["action"], "ignore"); self.assertEqual(p["row"]["next_action"], "postpone:2027-01-06"); self.assertEqual(p["draft"], "")

    def test_robot_never_answered(self):
        for h, f in [({"Auto-Submitted": "auto-generated"}, "hr@acme.com"), ({"Precedence": "bulk"}, "hr@acme.com"), ({}, "no-reply@acme.com"), ({}, "mailer-daemon@x.com")]:
            p = replies.handle(msg("Thanks for applying!", headers=h, frm=f), JOB, "live", ask=ask_with("ack"), now=NOW)
            self.assertEqual(p["action"], "ignore"); self.assertEqual(p["draft"], "")

    def test_low_confidence_escalates(self):
        self.assertEqual(replies.handle(msg("ok"), JOB, "live", ask=ask_with("ack", conf=0.6), now=NOW)["action"], "escalate")

    def test_resume_request_attaches_resume_for_jobs_only(self):
        m = msg("Could you please share your resume once more?")
        p = replies.handle(m, JOB, "live", ask=ask_with("send_resume_again"), now=NOW)
        self.assertEqual((p["action"], p["attach_resume"]), ("auto", True))
        self.assertEqual(replies.handle(m, DEV, "live", ask=ask_with("send_resume_again"), now=NOW)["action"], "escalate")

    def test_dev_ack_only(self):
        self.assertEqual(replies.handle(msg("Thanks, noted."), DEV, "live", ask=ask_with("ack"), now=NOW)["action"], "auto")
        self.assertEqual(replies.handle(msg("Are you still interested?"), DEV, "live", ask=ask_with("confirm_interest"), now=NOW)["action"], "escalate")

    def test_draft_mode_never_sends(self):
        for intent in ("ack", "send_resume_again", "confirm_interest"):
            self.assertNotEqual(replies.handle(msg("hello"), JOB, "draft", ask=ask_with(intent), now=NOW)["action"], "auto")


# ================= (1) the writer works from the whole thread =================
SUBJ = "Application: Payments Orchestration Product Manager | Yatharth Jain"
ORIG = "Hello Priya,\n\nI would like to be considered for the Payments Orchestration Product Manager role. At Lokal I built the in-house payment orchestration platform used by several apps.\n\nBest regards,\nYatharth"
FU1 = "Hello Priya,\n\nJust a quick follow-up on my application for the Payments Orchestration Product Manager role. I have attached my resume to the previous email.\n\nBest regards,\nYatharth"
THEIR = "Thanks for reaching out. We are under a hiring freeze until the Q3 planning cycle, so there are no openings for payments roles right now. We will keep your CV on file."


def thread(extra=()):
    base = [{"who": "us", "date": NOW - timedelta(days=19), "subject": SUBJ, "text": ORIG}, {"who": "us", "date": NOW - timedelta(days=18), "subject": "Re: " + SUBJ, "text": FU1},
            {"who": "them", "date": NOW - timedelta(days=17), "subject": "Re: " + SUBJ, "text": THEIR}]
    return base + list(extra)


class ThreadAware(unittest.TestCase):
    def writer(self, body, seen):
        def ask(system, user, **k):
            if system.startswith("You write ONE"):
                seen.append(user); return {"body": body}
            return {"intent": "no_roles_now", "confidence": 0.95, "opt_out_risk": 0.0, "summary": "x"}
        return ask

    def test_prompt_carries_the_whole_thread(self):
        seen = []
        body = "Thank you for explaining that the hiring freeze runs until the Q3 planning cycle. I wanted to check whether any payments orchestration product role has opened up since. If you would rather I did not write again, just reply 'stop' and I will remove you."
        out, used = core.write_reply("checkin", THEIR, "Priya", "Best regards,\nYatharth", "Lokal 20x", kind="checkin", step=1, what="Payments Orchestration Product Manager",
                                     thread=thread(), orig=(SUBJ, ORIG), ask=self.writer(body, seen))
        self.assertTrue(used)
        p = seen[0]
        for must in (SUBJ, "in-house payment orchestration platform", "Just a quick follow-up on my application", "hiring freeze until the Q3 planning cycle", "soft-no check-in 1 of 3"):
            self.assertIn(must, p)
        self.assertIn("hiring freeze", out); self.assertIn("reply 'stop'", out); self.assertTrue(out.startswith("Hello Priya,"))

    def test_checkin_cites_their_reason_and_names_the_role_even_without_a_model(self):
        out, used = core.write_reply("checkin", THEIR, "Priya", "Best regards,\nYatharth", "f", kind="checkin", step=2, what=core.role_from_subject(SUBJ), thread=thread(), orig=(SUBJ, ORIG))
        self.assertFalse(used)
        self.assertIn("Payments Orchestration Product Manager", out); self.assertIn("reply 'stop'", out)
        out3, _ = core.write_reply("checkin", THEIR, "Priya", "Best regards,\nYatharth", "f", kind="checkin", step=3, what="Payments Orchestration Product Manager")
        self.assertIn("will not write again", out3); self.assertIn("reply 'stop'", out3)

    def test_reply_draft_cites_what_they_said(self):
        seen = []
        their = "Thanks. Could you resend your resume? I would like to forward it to the payments orchestration team."
        ask = lambda s, u, **k: (seen.append(u) or {"body": "Please find my resume attached again. Happy to share more about the payments orchestration work for your team."}) if s.startswith("You write ONE") else {"intent": "send_resume_again", "confidence": .95, "summary": "x"}
        t = dict(JOB, thread=thread([{"who": "them", "date": NOW, "subject": "Re", "text": their}]), orig=(SUBJ, ORIG), country="")
        p = replies.handle(msg(their), t, "live", ask=ask, now=NOW)
        self.assertEqual(p["action"], "auto")
        self.assertIn("payments orchestration", p["draft"]); self.assertIn("THEIR LAST MESSAGE:\n" + their, seen[0]); self.assertIn("Just a quick follow-up", seen[0])

    def test_discarded_drafts(self):
        sign, base = "Best regards,\nYatharth", dict(kind="checkin", step=1, what="Payments Orchestration Product Manager", thread=thread(), orig=(SUBJ, ORIG))
        bad = {
            "nothing from the thread": "Hope you are doing well. Please keep me in mind for the future.",
            "repeats our earlier words": "Just a quick follow-up on my application for the Payments Orchestration Product Manager role. I have attached my resume to the previous email.",
            "invented number": "Following the hiring freeze, I can start in 45 days on payments work.",
            "invented link": "About the hiring freeze: see https://example.com/me for payments work.",
            "sensitive topic": "About the hiring freeze: my expected CTC is flexible for payments roles."}
        for why, body in bad.items():
            out, used = core.write_reply("checkin", THEIR, "Priya", sign, "Lokal 20x", ask=lambda s, u, **k: {"body": body}, **base)
            self.assertFalse(used, why); self.assertIn("reply 'stop'", out, why)

    def test_numbers_they_gave_may_be_cited(self):
        their = "We will revisit hiring on 15 January."
        out, used = core.write_reply("checkin", their, "Priya", "Best regards,\nYatharth", "Lokal 20x", kind="checkin", step=1, what="PM", thread=[{"who": "them", "date": NOW, "subject": "", "text": their}],
                                     orig=(SUBJ, ORIG), ask=lambda s, u, **k: {"body": "Thank you for the note that hiring will be revisited on 15 January. I will check in then. If you would rather I did not write again, reply 'stop'."})
        self.assertTrue(used)

    def test_sensitive_message_gets_only_the_holding_reply(self):
        called = []
        p = replies.handle(msg("Are you available for a call tomorrow at 4pm?"), dict(JOB, thread=thread(), orig=(SUBJ, ORIG)), "live", ask=lambda *a, **k: called.append(a) or {"intent": "ack", "confidence": .95}, now=NOW)
        self.assertEqual(p["action"], "escalate"); self.assertIn("I will confirm and get back to you", p["draft"])
        self.assertEqual(len(called), 1)                                               # only the classifier ran, the writer was never called


# ================= (3) country awareness =================
class Country(unittest.TestCase):
    def test_greeting_closing_by_market(self):
        self.assertEqual((core.greeting_for("Germany", "Anna"), core.closing_for("Germany")), ("Dear Anna,", "Kind regards,"))
        self.assertEqual((core.greeting_for("United States", "Sam"), core.closing_for("United States")), ("Hi Sam,", "Best,"))
        self.assertEqual((core.greeting_for("India", "Priya"), core.closing_for("India")), ("Hello Priya,", "Best regards,"))
        for unknown in ("", "Remote", "Narnia", None):
            self.assertEqual((core.greeting_for(unknown, "Lee"), core.closing_for(unknown)), ("Hello Lee,", "Best regards,"))       # default profile
        self.assertEqual(core.greeting_for("Germany", ""), "Dear Sir or Madam,")

    def test_spelling_follows_the_market(self):
        self.assertIn("optimisation", core.spell("Funnel optimization", "United Kingdom"))
        self.assertIn("optimization", core.spell("Funnel optimization", "United States"))
        self.assertIn("Lokal", core.spell("Lokal monetization", "Germany"))

    def test_localize_first_email(self):
        body = "Hi Anna,\n\nI build payment tools and optimization flows.\n\nThanks,\nYatharth"
        out = core.localize(body, "Germany")
        self.assertTrue(out.startswith("Dear Anna,")); self.assertIn("\nKind regards,\n", out); self.assertIn("optimisation", out)
        self.assertTrue(core.localize(body, "United States").startswith("Hi Anna,"))

    def test_tone_block_reaches_the_writer_and_visa_wording_is_truthful(self):
        blk = core.tone_block("Germany")
        self.assertIn("COUNTRY TONE", blk); self.assertIn("based in India", blk); self.assertNotIn("I hold", blk)
        seen = []
        core.write_reply("ack", "Thanks", "Anna", "Kind regards,\nY", "f", ask=lambda s, u, **k: seen.append(u) or {"body": "x"}, country="Germany", thread=[], orig=("", ""))
        self.assertIn("COUNTRY TONE for this email (DACH)", seen[0])

    def test_first_email_render_is_country_aware(self):
        import mailer
        prof = {"my_name": "Yatharth Jain", "my_phone": "+91 1", "my_linkedin": "in/y", "role": "PM"}
        d = {"role_title": "Product Manager", "opening": "I admire your payments optimization work.", "bullets": ["Scaled a marketplace about 20x at Lokal.", "Ran 23+ A/B tests at Lokal."], "closing": "Resume attached."}
        subj, body = mailer.render("Anna", d, prof, country="Germany")
        self.assertTrue(body.startswith("Dear Anna,")); self.assertIn("Kind regards,", body); self.assertIn("optimisation", body)
        subj, body = mailer.render("Sam", d, prof, country="United States")
        self.assertTrue(body.startswith("Hi Sam,")); self.assertIn("\nBest,\n", body); self.assertIn("optimization", body)


# ================= suppression list =================
class FakeTab:
    def __init__(self, rows): self.rows = rows; self.appended = []
    def get_all_values(self): return [list(r) for r in self.rows]
    def append_rows(self, rows, **k): self.appended += rows; self.rows += rows
    def update(self, **k):
        if k.get("range_name") == "A1": self.rows = [list(v) for v in k["values"]] + self.rows
    def freeze(self, **k): pass


class FakeSheet:
    def __init__(self, tabs): self.tabs = tabs
    def worksheet(self, n):
        if n in self.tabs: return self.tabs[n]
        raise KeyError(n)
    def add_worksheet(self, n, r, c): self.tabs[n] = FakeTab([]); return self.tabs[n]


class Suppression(unittest.TestCase):
    def test_load_add_idempotent(self):
        sp = FakeSheet({})
        self.assertEqual(suppression.load(sp), set())
        self.assertEqual(suppression.add(sp, [("HR@Acme.com", "opt-out"), ("hr@acme.com", "again"), ("junk", "x")]), 1)
        self.assertEqual(suppression.add(sp, [("hr@acme.com", "opt-out")]), 0)
        sup = suppression.load(sp)
        self.assertEqual(sup, {"hr@acme.com"}); self.assertTrue(suppression.blocked("Name <HR@acme.com>", sup))

    def test_devleads_save_never_queues_a_suppressed_address(self):
        import devleads
        tab = FakeTab([devleads.HEADER])
        tab.col_count = len(devleads.HEADER); tab.row_values = lambda n: devleads.HEADER; tab.batch_update = lambda *a, **k: None
        sp = FakeSheet({devleads.TAB: tab, suppression.TAB: FakeTab([suppression.HEADER, ["bad@acme.com", "opt-out", "", ""]])})
        mk = lambda email, url: {"email": email, "url": url, "company": "Acme", "name": "", "pitch": "saas_build", "text": "t", "source": "Funding X", "country": "India"}
        new = devleads.save(sp, [mk("bad@acme.com", "u1"), mk("good@acme.com", "u2")])
        self.assertEqual([r[0] for r in new], ["good@acme.com"])


# ================= soft-no triage with a fake mailbox =================
class Triage(unittest.TestCase):
    def setUp(self):
        self.real = (core.connect, core.messages_from)
        class M:
            def logout(self): pass
        core.connect = lambda u, p: M()

    def tearDown(self):
        core.connect, core.messages_from = self.real

    def row(self, **k):
        r = {"status": "followup2 sent", "first_sent": "2026-12-15 09:00", "reply_at": "", "next_action": "", "reply_class": "", "sender": "me@x.com", "to": "hr@acme.com"}
        r.update(k); return r

    def run_tri(self, rows, mails, intent="other", date="", risk=0.0):
        core.messages_from = lambda m, addr, since: mails
        return core.triage_rows(rows, lambda r: r["to"], lambda r: True, lambda r: ("me@x.com", "pw"), ask=ask_with(intent, date=date, risk=risk), now=NOW)

    def mail(self, text, auto=False, hrs=None, when=NOW):
        m = msg(text, headers=hrs or ({"Auto-Submitted": "auto-replied"} if auto else {})); m["date"] = when; return m

    def test_no_reply_leaves_the_row_untouched(self):
        r = self.row(); before = dict(r); self.run_tri([r], [])
        r.pop("_triaged"); self.assertEqual(r, before)

    def test_opt_out_suppresses(self):
        r = self.row(); self.run_tri([r], [self.mail("please unsubscribe me")], "opt_out")
        self.assertEqual((r["status"], r["next_action"], r["_suppress"]), ("opted_out", "stop_forever", True))

    def test_soft_no_moves_to_checkin_lane(self):
        r = self.row(); self.run_tri([r], [self.mail("No openings right now, we will keep your CV.")], "no_roles_now")
        self.assertEqual((r["status"], r["next_action"], r["reply_class"]), ("no_roles_now", "checkin:1", "no_roles_now"))

    def test_second_reply_reclassifies_and_opt_out_stops_everything(self):
        r = self.row(status="no_roles_now", next_action="checkin:2", reply_at="2026-12-16 09:00", reply_class="no_roles_now")
        self.run_tri([r], [self.mail("Stop writing to me.", when=NOW)], "opt_out")
        self.assertEqual((r["status"], r["next_action"], r["_suppress"]), ("opted_out", "stop_forever", True))

    def test_person_reply_goes_to_engine_and_ooo_postpones(self):
        r = self.row(); self.run_tri([r], [self.mail("Please send details")], "asks_question")
        self.assertEqual((r["status"], r["next_action"]), ("replied", "engine"))
        r = self.row(); self.run_tri([r], [self.mail("back on 5 Jan 2027", auto=True)], "ooo_or_later", "2027-01-05")
        self.assertEqual((r["status"], r["next_action"]), ("followup2 sent", "postpone:2027-01-06"))

    def test_early_states_untouched_and_no_model_means_old_behaviour(self):
        r = self.row(status="followup1 sent"); self.assertEqual(self.run_tri([r], [self.mail("hi")]), 0)
        os.environ.pop("OPENAI_API_KEY", None)
        self.assertEqual(core.triage_rows([self.row()], lambda r: r["to"], lambda r: True, lambda r: ("me@x.com", "pw")), 0)


# ================= send_due end to end with fake mail: suppression, check-ins, and NO CHANGE for threads with no reply =================
GOLDEN_FU = ["Hi {first_name},\n\nJust a quick follow-up on my application for the {role} role. I've attached my resume to the previous email and would love to know if there's anything else you need from my side.\n\nThanks,\n{my_name}\n{my_phone}\n{my_linkedin}",
             "Hi {first_name},\n\nFollowing up once more on my application for the {role} role. I remain very interested and happy to share work samples or find a time to speak. If the position has been filled, no worries at all, and I'd appreciate being kept in mind for future openings.\n\nBest regards,\n{my_name}\n{my_phone}\n{my_linkedin}",
             "Hi {first_name},\n\nA week on, I wanted to check whether the {role} role is still open. I'd be glad to share anything that helps, such as work samples, references or a short call, whenever suits you.\n\nThanks,\n{my_name}\n{my_phone}\n{my_linkedin}",
             "Hi {first_name},\n\nTwo weeks since my application for the {role} role, so a gentle nudge in case it got buried. If the team is still hiring I'd love a conversation, and if priorities have changed, a quick note either way would help.\n\nBest regards,\n{my_name}\n{my_phone}\n{my_linkedin}",
             "Hi {first_name},\n\nA last note on the {role} role. If it's still open or similar roles come up in the coming months, I'd be happy to talk. I won't write again after this. Thank you for your time.\n\nBest regards,\n{my_name}\n{my_phone}\n{my_linkedin}"]
GOLDEN_DEV_FU = ['Bumping this in case it got buried. Happy to send a short outline or jump on a quick call, whichever is easier.', "Following up once more. If it helps, I can send a one-page outline of how we'd approach {what}.", "A week on and still glad to help with {what}. Even a one-word 'later' works for me.", 'Two weeks now. If priorities have shifted, no problem at all. If not, we could start with a short paid discovery to scope it properly.', 'Last note from me on this. If {what} comes up later, you know where to find me. Thanks for your time.']      # pinned on purpose: changed on request (shorter, plain, person-sounding)


def original_next_followup(r, today):
    """The follow-up schedule exactly as it was before the reply work (days 1, 3, 7, 14, 30 from first_sent)."""
    days = (1, 3, 7, 14, 30)
    st = r.get("status", "")
    age = (today - datetime.strptime(r["first_sent"][:10], "%Y-%m-%d").date()).days
    for n in range(1, 6):
        if st == ("sent" if n == 1 else f"followup{n-1} sent"):
            return (f"f{n}", n) if age >= days[n - 1] else None
    return None


class NoReplyUnchanged(unittest.TestCase):
    def test_templates_are_byte_identical(self):
        import mailer, dev_send
        prof = mailer.profile()
        for i, g in enumerate(GOLDEN_FU, start=1):
            t = getattr(mailer, f"FOLLOWUP_{i}")
            self.assertEqual(t.format(first_name="Priya", at_company="", **prof), g.format(first_name="Priya", **prof), i)       # no company -> exactly the old text
            self.assertIn(" at Acme", t.format(first_name="Priya", at_company=" at Acme", **prof), i)                              # company known -> named once
        self.assertEqual(dev_send.FU[:5], GOLDEN_DEV_FU)                                  # the first five dev follow-ups are untouched (6 and 7 are new)
        self.assertEqual((mailer.FOLLOWUP1_DAYS, mailer.FOLLOWUP2_DAYS, mailer.FOLLOWUP3_DAYS, mailer.FOLLOWUP4_DAYS, mailer.FOLLOWUP5_DAYS), (1, 3, 7, 14, 30))

    def test_schedule_identical_for_every_status_and_age(self):
        import mailer
        today = datetime.now(timezone.utc).date()
        for st in ("sent", "followup1 sent", "followup2 sent", "followup3 sent", "followup4 sent", "replied", "queued", "bounced", "followup7 sent"):
            for age in range(0, 70):
                r = {"status": st, "first_sent": (datetime.now(timezone.utc) - timedelta(days=age)).strftime("%Y-%m-%d %H:%M"), "next_action": "", "reply_class": ""}
                self.assertEqual(mailer.next_followup(r), original_next_followup(r, today), (st, age))      # days 1/3/7/14/30: exactly as before
                self.assertIsNone(mailer.next_checkin(r), (st, age))                      # a thread that never replied never enters the check-in lane

    def test_triage_without_a_reply_changes_nothing(self):
        real = (core.connect, core.messages_from)
        class M:
            def logout(self): pass
        core.connect = lambda u, p: M(); core.messages_from = lambda m, a, s: []
        try:
            now = datetime.now(timezone.utc)
            rows = [{"status": st, "first_sent": (now - timedelta(days=age)).strftime("%Y-%m-%d %H:%M"), "reply_at": "", "next_action": "", "reply_class": "", "sender": "me@x.com", "to": "a@b.com"}
                    for st, age in (("followup2 sent", 8), ("followup3 sent", 15), ("followup4 sent", 31))]
            before = [dict(r) for r in rows]
            core.triage_rows(rows, lambda r: r["to"], lambda r: True, lambda r: ("me@x.com", "pw"), ask=ask_with("other"), now=now)
            for r, b in zip(rows, before):
                r.pop("_triaged", None); self.assertEqual(r, b)
        finally:
            core.connect, core.messages_from = real


class FakeLog:
    def __init__(self, header, rows): self.vals = [header] + rows; self.col_count = len(header); self.batches = []; self.appended = []
    def get_all_values(self): return [list(r) for r in self.vals]
    def update(self, **k): pass
    def batch_update(self, data, **k): self.batches.append(data)
    def append_rows(self, rows, **k): self.appended += rows; return {"updates": {"updatedRange": "sent_log!A9:A9"}}
    def add_cols(self, n): self.col_count += n


class FakeSheet1:
    def row_values(self, n): return ["post_url", "country", "company"]
    def col_values(self, n): return {1: ["post_url", "u-de"], 2: ["country", "Germany"], 3: ["company", "Acme GmbH"]}[n]


class SendDueEndToEnd(unittest.TestCase):
    def setUp(self):
        import mailer, smtplib
        self.mailer = mailer
        self.sent = []
        outer = self
        class SMTP:
            def __init__(self, *a, **k): pass
            def login(self, *a): pass
            def send_message(self, m): outer.sent.append(m)
            def quit(self): pass
        self.real = (smtplib.SMTP_SSL, mailer.check_replies, mailer.check_bounces, mailer.GAP_MIN, mailer.GAP_MAX, mailer.DRY_RUN)
        smtplib.SMTP_SSL = SMTP
        mailer.check_replies = lambda *a, **k: None; mailer.check_bounces = lambda *a, **k: None
        mailer.GAP_MIN = mailer.GAP_MAX = 0; mailer.DRY_RUN = False
        os.environ.pop("OPENAI_API_KEY", None)

    def tearDown(self):
        import smtplib
        smtplib.SMTP_SSL, self.mailer.check_replies, self.mailer.check_bounces, self.mailer.GAP_MIN, self.mailer.GAP_MAX, self.mailer.DRY_RUN = self.real

    def row(self, to, status, age, **k):
        d = dict.fromkeys(self.mailer.LOG_HEADER, "")
        d.update(to=to, status=status, first_sent=(datetime.now(timezone.utc) - timedelta(days=age)).strftime("%Y-%m-%d %H:%M"), author="Priya", subject=SUBJ,
                 body="orig", post_url="u-de", message_id="<m-" + to + ">", sender="me@x.com")
        d.update(k)
        return [d[h] for h in self.mailer.LOG_HEADER]

    def run_send(self, rows, suppressed=()):
        m = self.mailer
        tabs = {m.LOG_TAB: FakeLog(m.LOG_HEADER, rows)}
        if suppressed:
            tabs[suppression.TAB] = FakeTab([suppression.HEADER] + [[a, "opt-out", "", ""] for a in suppressed])
        ss = FakeSheet(tabs); ss.sheet1 = FakeSheet1()
        out = m.send_due(ss)
        by = {r["to"]: r for r in out}
        mails = {x["To"]: x for x in self.sent}
        return by, mails

    def test_noreply_threads_get_the_identical_templates_and_end_the_same_way(self):
        m = self.mailer
        by, mails = self.run_send([self.row("a@one.com", "followup2 sent", 8, post_url="u-none"), self.row("b@two.com", "followup4 sent", 31, post_url="u-none"),
                                   self.row("c@three.com", "followup1 sent", 2, post_url="u-none"), self.row("d@four.com", "sent", 1, post_url="u-none")])
        prof = m.profile()
        exp = lambda i: GOLDEN_FU[i - 1].format(first_name="Priya", **prof).strip() + "\n"
        self.assertEqual(mails["a@one.com"].get_content(), exp(3))             # day 7 follow-up, exact template text
        self.assertEqual(mails["b@two.com"].get_content(), exp(5))             # day 30: still the day-30 text; #5 is no longer the end of the route
        self.assertEqual(mails["d@four.com"].get_content(), exp(1))
        self.assertEqual((by["a@one.com"]["status"], by["b@two.com"]["status"], by["d@four.com"]["status"]), ("followup3 sent", "followup5 sent", "followup1 sent"))
        self.assertNotIn("c@three.com", mails)                                 # day 2: follow-up 2 is not due until day 3
        for to in mails:
            self.assertEqual(by[to]["next_action"], ""); self.assertEqual(by[to]["checkin_log"], "")

    def test_known_country_and_company_personalise_the_template_without_a_model(self):
        by, mails = self.run_send([self.row("a@one.com", "followup2 sent", 8)])               # post_url u-de -> Germany, Acme GmbH
        body = mails["a@one.com"].get_content()
        self.assertTrue(body.startswith("Dear Priya,")); self.assertIn("role at Acme GmbH is still open", body); self.assertIn("\nKind regards,\n", body)
        self.assertEqual(by["a@one.com"]["status"], "followup3 sent")

    def test_soft_no_threads_get_checkins_at_14_30_60_then_stop(self):
        by, mails = self.run_send([self.row("a@one.com", "no_roles_now", 14, next_action="checkin:1"), self.row("b@two.com", "no_roles_now", 13, next_action="checkin:1"),
                                   self.row("c@three.com", "no_roles_now", 31, next_action="checkin:2"), self.row("d@four.com", "no_roles_now", 60, next_action="checkin:3"),
                                   self.row("e@five.com", "no_roles_now", 90, next_action="done")])
        self.assertEqual(sorted(mails), ["a@one.com", "c@three.com", "d@four.com"])        # day 13 and 'done' send nothing
        self.assertEqual((by["a@one.com"]["next_action"], by["c@three.com"]["next_action"], by["d@four.com"]["next_action"]), ("checkin:2", "checkin:3", "done"))
        body = mails["a@one.com"].get_content()
        self.assertTrue(body.startswith("Dear Priya,"))                                     # post_url u-de -> Germany -> formal greeting
        self.assertIn("Kind regards,", body); self.assertIn("Payments Orchestration Product Manager", body); self.assertIn("reply 'stop'", body)
        self.assertIn("will not write again", mails["d@four.com"].get_content())            # the day-60 note is the last
        self.assertEqual(by["a@one.com"]["status"], "no_roles_now"); self.assertTrue(by["a@one.com"]["checkin_log"].startswith("1:"))

    def test_suppressed_address_is_never_contacted(self):
        by, mails = self.run_send([self.row("gone@one.com", "followup2 sent", 8), self.row("ok@two.com", "followup2 sent", 8), self.row("gone@three.com", "no_roles_now", 20, next_action="checkin:1")],
                                  suppressed=("gone@one.com", "GONE@three.com"))
        self.assertEqual(list(mails), ["ok@two.com"])
        self.assertEqual((by["gone@one.com"]["status"], by["gone@three.com"]["status"]), ("suppressed", "suppressed"))


class ZeroModelCalls(unittest.TestCase):
    """Cost rule: threads with no reply never touch OpenAI; cheap rules place obvious replies; the model is only for what the rules cannot place."""
    def setUp(self):
        import openai
        self.calls = []
        self.real = (core._chat, openai.OpenAI)
        outer = self
        def boom(*a, **k): outer.calls.append(a); raise AssertionError("OpenAI must not be called here")
        core._chat = boom
        class Client:
            def __init__(self, *a, **k): boom()
        openai.OpenAI = Client
        os.environ["OPENAI_API_KEY"] = "test-key"

    def tearDown(self):
        import openai
        core._chat, openai.OpenAI = self.real
        os.environ.pop("OPENAI_API_KEY", None)

    def test_no_reply_follow_up_run_makes_zero_calls(self):
        t = SendDueEndToEnd("test_noreply_threads_get_the_identical_templates_and_end_the_same_way")
        t.setUp(); os.environ["OPENAI_API_KEY"] = "test-key"
        try:
            real = (core.connect, core.messages_from)
            class M:
                def logout(self): pass
            core.connect = lambda u, p: M(); core.messages_from = lambda m, a, s: []          # the mailbox holds no reply from anyone
            by, mails = t.run_send([t.row("a@one.com", "followup2 sent", 8), t.row("b@two.com", "followup3 sent", 15), t.row("c@three.com", "followup4 sent", 31),
                                    t.row("d@four.com", "sent", 1, post_url="u-none")])
            self.assertEqual(sorted(mails), ["a@one.com", "b@two.com", "c@three.com", "d@four.com"])
        finally:
            core.connect, core.messages_from = real
            t.tearDown()
        self.assertEqual(self.calls, [])

    def test_rule_classified_replies_make_zero_calls(self):
        cases = [("Please unsubscribe me.", "", {}, "opt_out"), ("stop", "", {}, "opt_out"), ("Do not contact us again", "", {}, "opt_out"),
                 ("We have no openings at the moment.", "", {}, "no_roles_now"), ("We are not hiring right now.", "", {}, "no_roles_now"),
                 ("I am out of office until 5 January 2027.", "Automatic reply", {"Auto-Submitted": "auto-replied"}, "ooo_or_later"),
                 ("Delivery has failed", "Undeliverable", {}, "ooo_or_later"), ("Thank you, noted.", "", {}, "ack"),
                 ("Could you resend your resume please?", "", {}, "send_resume_again"), ("Not interested.", "", {}, "opt_out"),
                 ("Message not delivered", "", {"X-Autoreply": "yes"}, "auto_reply")]
        for text, subj, hdrs, want in cases:
            auto = core.is_automated(hdrs, "hr@acme.com", subj)
            self.assertEqual(core.classify(text, subj, auto)["intent"], want, text)
        self.assertEqual(core.classify("", "", core.is_automated({}, "mailer-daemon@googlemail.com", "x"))["intent"], "auto_reply")
        self.assertEqual(self.calls, [])

    def test_only_unplaceable_replies_call_the_model_once(self):
        core._chat = lambda s, u, **k: self.calls.append(1) or {"intent": "asks_question", "confidence": .9, "opt_out_risk": 0, "summary": "x"}
        self.assertEqual(core.classify("Can you tell me more about your experience with SQL and dashboards?")["intent"], "asks_question")
        self.assertEqual(len(self.calls), 1)

    def test_expected_calls_per_step(self):
        n = []
        core._chat = lambda s, u, **k: n.append(s[:12]) or ({"body": "Thank you for sharing the hiring freeze reason; has any payments orchestration role opened up? If you would rather I did not write again, reply 'stop'."} if s.startswith("You write ONE") else {"intent": "other", "confidence": .5, "opt_out_risk": 0, "summary": "x"})
        core.write_reply("checkin", THEIR, "Priya", "Best regards,\nY", "f", kind="checkin", step=1, what="Payments Orchestration Product Manager", thread=thread(), orig=(SUBJ, ORIG))
        self.assertEqual(len(n), 1)                                                                  # one call per check-in
        n.clear()
        p = replies.handle(msg("Are you available for a call tomorrow at 4pm?"), dict(JOB, thread=thread()), "live", now=NOW)
        self.assertEqual((p["action"], len(n)), ("escalate", 1))                                      # classification only; the holding reply is fixed text
        n.clear()
        p = replies.handle(msg("No openings, we will keep your CV on file."), dict(JOB, thread=thread()), "live", now=NOW)
        self.assertEqual((p["action"], len(n)), ("checkin", 0))                                       # rules only, nothing written
        p = replies.handle(msg("Please remove me from your list."), dict(JOB, thread=thread()), "live", now=NOW)
        self.assertEqual((p["action"], len(n)), ("stop_forever", 0))


def to_list(d):
    import mailer
    return [d.get(h, "") for h in mailer.LOG_HEADER]


class SevenStepRoute(unittest.TestCase):
    """No-reply threads: days 1/3/7/14/30 as before, then 60 and 90, then done."""
    STAMP = "%Y-%m-%d %H:%M"
    DAYS = [(1, 1), (3, 2), (7, 3), (14, 4), (30, 5), (60, 6), (90, 7)]

    def simulate(self, up_to=100):
        import mailer
        base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
        r = {"status": "sent", "first_sent": base.strftime(self.STAMP), "next_action": ""}
        r.update({c: "" for c in mailer.FU_COLS})
        events = []
        for age in range(0, up_to + 1):
            today = base + timedelta(days=age)
            nf = mailer.next_followup(r, today)
            if nf:
                events.append((age, nf[1])); r["status"] = f"followup{nf[1]} sent"; r[mailer.FU_COLS[nf[1] - 1]] = today.strftime(self.STAMP)
        return events, r

    def test_1_schedule_table_ages_0_to_100(self):
        import mailer
        events, final = self.simulate(100)
        self.assertEqual(events, self.DAYS)                                    # exactly one follow-up becomes due on each of these ages, nothing in between
        self.assertEqual(final["status"], "followup7 sent")
        self.assertEqual(mailer.status_text(final), "Follow-up 7 sent (done)")
        self.assertEqual(self.simulate(400)[0], self.DAYS)                     # and nothing after day 90, ever
        base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
        for age in range(0, 101):                                              # the full table: which follow-up a thread waiting at each stage is due, age by age
            for stage, last_day in enumerate((0, 1, 3, 7, 14, 30, 60, 90)):    # stage k = follow-up k already sent
                r = {"status": "sent" if stage == 0 else f"followup{stage} sent", "first_sent": base.strftime(self.STAMP), "next_action": ""}
                r.update({c: (base + timedelta(days=d)).strftime(self.STAMP) for c, d in zip(mailer.FU_COLS, (1, 3, 7, 14, 30, 60, 90)) if d <= last_day})
                got = mailer.next_followup(r, base + timedelta(days=age))
                want = ("f%d" % (stage + 1), stage + 1) if stage < 7 and age >= self.DAYS[stage][0] else None
                self.assertEqual(got, want, (stage, age))

    def test_3_migration_of_old_follow_up_5_done_rows(self):
        import mailer
        base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
        f = lambda d: (base + timedelta(days=d)).strftime(self.STAMP)
        old = lambda: {"status": "followup5 sent", "first_sent": f(0), "next_action": "", "followup1_sent": f(1), "followup2_sent": f(3), "followup3_sent": f(7),
                       "followup4_sent": f(14), "followup5_sent": f(30), "followup6_sent": "", "followup7_sent": ""}
        self.assertIsNone(mailer.next_followup(old(), base + timedelta(days=59)))
        self.assertEqual(mailer.next_followup(old(), base + timedelta(days=60)), ("f6", 6))               # continues exactly where the old route ended
        r = old(); r["status"], r["followup6_sent"] = "followup6 sent", f(100)                           # a 100-day-old thread gets #6 now ...
        for d in (100, 101, 120, 129):
            self.assertIsNone(mailer.next_followup(r, base + timedelta(days=d)), d)                       # ... and #7 no earlier than a normal 30-day interval later
        self.assertEqual(mailer.next_followup(r, base + timedelta(days=130)), ("f7", 7))
        self.assertIsNone(mailer.next_followup(dict(old(), status="followup4 sent", followup5_sent=""), base + timedelta(days=13)))      # statuses only ever move forward

    def test_templates_are_new_and_do_not_repeat_earlier_wording(self):
        import mailer
        strip = lambda t: "\n".join(l for l in t.split("\n") if not l.startswith(("Hi ", "Thanks", "Best regards", "{my_")))
        grams = lambda t: core._grams(t.replace("{role}", "").replace("{at_company}", ""))
        earlier = [grams(strip(getattr(mailer, f"FOLLOWUP_{i}"))) for i in range(1, 6)]
        for n in (6, 7):
            g = grams(strip(getattr(mailer, f"FOLLOWUP_{n}")))
            for e in earlier:
                self.assertEqual(g & e, set(), n)
        no_optout = lambda t: "\n".join(l for l in strip(t).split("\n") if "reply stop" not in l.lower())        # #6 and #7 deliberately share the plain opt-out line
        self.assertEqual(grams(no_optout(mailer.FOLLOWUP_6)) & grams(no_optout(mailer.FOLLOWUP_7)), set())
        for n in (6, 7):
            t = getattr(mailer, f"FOLLOWUP_{n}")
            self.assertIn("just reply stop and i won't write again", t.lower()); self.assertLess(len(t.split()), 90)
        self.assertIn("any other roles open, product or adjacent", mailer.FOLLOWUP_6)


class RouteEndToEnd(SendDueEndToEnd):
    def stamp(self, d):
        return (datetime.now(timezone.utc) - timedelta(days=d)).strftime("%Y-%m-%d %H:%M")

    def test_2_new_follow_ups_use_templates_only_and_zero_model_calls(self):
        import openai
        calls = []
        real = (core._chat, openai.OpenAI)
        def boom(*a, **k): calls.append(1); raise AssertionError("OpenAI must not be called for follow-ups 6 and 7")
        core._chat = boom
        class Client:
            def __init__(self, *a, **k): boom()
        openai.OpenAI = Client; os.environ["OPENAI_API_KEY"] = "test-key"
        rc = (core.connect, core.messages_from)
        class M:
            def logout(self): pass
        core.connect = lambda u, p: M(); core.messages_from = lambda m, a, s: []
        try:
            by, mails = self.run_send([self.row("a@one.com", "followup5 sent", 61, post_url="u-none", followup5_sent=self.stamp(31)),
                                       self.row("b@two.com", "followup6 sent", 91, post_url="u-none", followup5_sent=self.stamp(61), followup6_sent=self.stamp(31)),
                                       self.row("c@three.com", "followup5 sent", 61)])      # u-de: Germany, Acme GmbH
        finally:
            core.connect, core.messages_from = rc
            core._chat, openai.OpenAI = real; os.environ.pop("OPENAI_API_KEY", None)
        self.assertEqual(calls, [])
        prof = self.mailer.profile()
        a, b, c = (mails[x].get_content() for x in ("a@one.com", "b@two.com", "c@three.com"))
        self.assertEqual(a, self.mailer.FOLLOWUP_6.format(first_name="Priya", at_company="", **prof).strip() + "\n")
        self.assertEqual(b, self.mailer.FOLLOWUP_7.format(first_name="Priya", at_company="", **prof).strip() + "\n")
        self.assertTrue(c.startswith("Dear Priya,")); self.assertIn("application at Acme GmbH", c); self.assertIn("Kind regards,", c)       # country greeting + company, still only a template
        self.assertEqual((by["a@one.com"]["status"], by["b@two.com"]["status"]), ("followup6 sent", "followup7 sent"))
        self.assertTrue(by["a@one.com"]["followup6_sent"] and by["b@two.com"]["followup7_sent"])

    def test_4_old_thread_never_gets_both_in_one_run_or_the_next_hour(self):
        by, mails = self.run_send([self.row("old@one.com", "followup5 sent", 150, post_url="u-none", followup5_sent=self.stamp(120))])
        self.assertEqual(len(self.sent), 1); self.assertEqual(by["old@one.com"]["status"], "followup6 sent")
        self.assertIn("any other roles open", mails["old@one.com"].get_content())
        self.sent.clear()                                                                      # the next hourly run, with the saved data
        by2, mails2 = self.run_send([to_list(by["old@one.com"])])
        self.assertEqual(self.sent, []); self.assertEqual(by2["old@one.com"]["status"], "followup6 sent")

    def test_5_suppressed_soft_no_and_other_threads_never_get_them(self):
        postpone = (datetime.now(timezone.utc) + timedelta(days=9)).strftime("%Y-%m-%d")
        rows = [self.row("gone@one.com", "followup5 sent", 100, post_url="u-none", followup5_sent=self.stamp(70)),               # on the suppression list
                self.row("soft@two.com", "no_roles_now", 100, post_url="u-none", next_action="done"),                           # polite no, schedule finished
                self.row("soft@three.com", "no_roles_now", 100, post_url="u-none", next_action="checkin:3"),                    # polite no, day-60 check-in due: gets THAT, not the new note
                self.row("opt@four.com", "opted_out", 100, post_url="u-none"), self.row("rep@five.com", "replied", 100, post_url="u-none"),
                self.row("wait@six.com", "followup5 sent", 100, post_url="u-none", followup5_sent=self.stamp(70), next_action="postpone:" + postpone)]
        by, mails = self.run_send(rows, suppressed=("gone@one.com",))
        self.assertEqual(list(mails), ["soft@three.com"])
        self.assertIn("reply 'stop'", mails["soft@three.com"].get_content()); self.assertNotIn("any other roles open", mails["soft@three.com"].get_content())
        self.assertEqual(by["gone@one.com"]["status"], "suppressed")
        self.assertEqual(by["opt@four.com"]["status"], "opted_out"); self.assertEqual(by["rep@five.com"]["status"], "replied")

    def test_caps_still_apply_to_the_new_follow_ups(self):
        self.mailer.MAX_PER_DOMAIN = 1
        try:
            self.run_send([self.row("x@same.com", "followup5 sent", 61, post_url="u-none", followup5_sent=self.stamp(31)),
                           self.row("y@same.com", "followup5 sent", 62, post_url="u-none", followup5_sent=self.stamp(32))])
        finally:
            self.mailer.MAX_PER_DOMAIN = int(os.getenv("MAX_PER_DOMAIN_24H", "2"))
        self.assertEqual(len(self.sent), 1)                                                    # the per-domain limit applies to #6 / #7 like any other email


class DevRoute(unittest.TestCase):
    def test_dev_templates_extended_without_a_model(self):
        import dev_send
        self.assertEqual(len(dev_send.FU), 7)
        a = dev_send.FU[5].format(what="a product build", **dev_send.fu_names({"name": "anna berg", "company": "Acme"}))
        self.assertTrue(a.startswith("Hi Anna,")); self.assertIn("at Acme", a); self.assertIn("just reply stop and I won't write again", a)
        b = dev_send.FU[6].format(what="a product build", **dev_send.fu_names({"name": "", "company": ""}))
        self.assertTrue(b.startswith("Hi there,")); self.assertIn("Just reply stop and I won't write again", b); self.assertNotIn(" at ", b.split("\n\n")[1][:25])


class Schedule2(unittest.TestCase):
    def test_postpone_and_status_text(self):
        import mailer
        today = datetime.now(timezone.utc)
        r = {"status": "followup2 sent", "first_sent": (today - timedelta(days=10)).strftime("%Y-%m-%d %H:%M"), "next_action": ""}
        self.assertEqual(mailer.next_followup(r), ("f3", 3))
        r["next_action"] = "postpone:" + (today + timedelta(days=5)).strftime("%Y-%m-%d")
        self.assertIsNone(mailer.next_followup(r))
        self.assertEqual(mailer.status_text({"status": "opted_out"}), "Opted out (never contact again)")
        self.assertTrue(mailer.status_text({"status": "no_roles_now", "next_action": "checkin:2"}).startswith("No roles now"))
        self.assertEqual(mailer.LOG_HEADER[-6:], ["reply_class", "reply_at", "next_action", "checkin_log", "followup6_sent", "followup7_sent"])
        self.assertEqual(mailer.status_text({"status": "followup5 sent"}), "Follow-up 5 sent")          # no longer 'done'
        self.assertEqual(mailer.status_text({"status": "followup6 sent"}), "Follow-up 6 sent")
        self.assertEqual(mailer.status_text({"status": "followup7 sent"}), "Follow-up 7 sent (done)")


class Learn(unittest.TestCase):
    def test_sanitize_removes_identifiers(self):
        import reply_learn as rl
        t = "Hi Priya Sharma,\nSure, call me on +91 98765 43210 or mail priya@acme.com. See https://acme.com/jobs and www.acme.in\nThanks,\nYatharth Jain"
        s = rl.sanitize(t)
        for bad in ("Priya", "98765", "priya@acme.com", "acme.com", "acme.in", "Yatharth"):
            self.assertNotIn(bad, s)
        self.assertIn("[NAME]", s)

    def test_guide_lines_that_copy_source_are_dropped(self):
        import reply_learn as rl
        src = ["I will share the detailed product roadmap document by tomorrow evening for your review"]
        lines = [("tone", "Direct and warm, short sentences."), ("how_he_answers", "says I will share the detailed product roadmap document by tomorrow evening"),
                 ("tone", "reach me on priya@acme.com"), ("tone", "see https://x.com/a")]
        keep, dropped = rl.validate_guide(lines, src)
        self.assertEqual([t for _, t in keep], ["Direct and warm, short sentences."]); self.assertEqual(dropped, 3)

    def test_distil_flattens_sections(self):
        import reply_learn as rl
        out = rl.distil(["a b c"], ["d e f"], ask=lambda s, u, **k: {"guide": {"tone": ["warm", "brief"], "avoid": "emojis"}})
        self.assertEqual(out, [("tone", "warm"), ("tone", "brief"), ("avoid", "emojis")])


class FakeIMAP:
    def uid(self, cmd, *a):
        if cmd == "SEARCH":
            return "OK", [b"11 12 13"]
        hdr = lambda i, frm, irt="": (f"{i} (UID {i} BODY[HEADER.FIELDS (FROM)] {{10}}".encode(), f"From: {frm}\r\nSubject: s\r\nMessage-ID: <m{i}@x>\r\n{('In-Reply-To: ' + irt + chr(13) + chr(10)) if irt else ''}".encode())
        return "OK", [hdr(11, "A <hr@acme.com>"), b")", hdr(12, "News <news@spam.com>"), b")", hdr(13, "Z <z@other.com>", "<out1@x>"), b")"]
    def logout(self): pass


class Scan(unittest.TestCase):
    def test_batch_scan_matches_only_our_threads(self):
        real = core.connect; core.connect = lambda u, p: FakeIMAP()
        try:
            tgt1 = {"kind": "job", "row": {}, "addr": "hr@acme.com", "account": "me@x.com", "msgid": "<out0@x>"}
            tgt2 = {"kind": "job", "row": {}, "addr": "other@z.com", "account": "me@x.com", "msgid": "<out1@x>"}
            found, seen = replies.scan("me@x.com", "pw", {"hr@acme.com": tgt1}, {"<out1@x>": tgt2}, NOW)
        finally:
            core.connect = real
        self.assertEqual(seen, 3)
        self.assertEqual(sorted(x[1] for x in found), [b"11", b"13"])


class Env(unittest.TestCase):
    def test_blank_variable_means_default(self):
        os.environ["X_TEST_N"] = ""; self.assertEqual(core.env_int("X_TEST_N", 20), 20)
        os.environ["X_TEST_N"] = "7"; self.assertEqual(core.env_int("X_TEST_N", 20), 7)
        os.environ["X_TEST_N"] = "abc"; self.assertEqual(core.env_int("X_TEST_N", 20), 20)


if __name__ == "__main__":
    unittest.main()


class DevLane(unittest.TestCase):
    def test_dev_check_in_and_columns(self):
        import dev_send
        self.assertEqual(dev_send.HEADER[-6:], ["reply_class", "reply_at", "next_action", "checkin_log", "followup6_sent", "followup7_sent"])
        os.environ.pop("OPENAI_API_KEY", None)
        r = {"name": "Anna Berg", "email": "anna@acme.de", "subject": "Saas build for Acme", "body": "orig", "first_sent": "2026-12-01 09:00", "country": "Germany"}
        body = dev_send.checkin_body(r, 1, "me@x.com", "pw", {"DEV_NAME": "Yatharth", "DEV_PHONE": ""}, "", "building and launching a product")
        self.assertTrue(body.startswith("Dear Anna,")); self.assertIn("building and launching a product", body); self.assertIn("reply 'stop'", body); self.assertIn("Kind regards,", body)

    def test_dev_follow_up_texts_unchanged_without_a_known_country(self):
        import reply_core as c
        t = "Quick follow-up on my note below.\n\nThanks,\nYatharth"
        self.assertEqual(c.follow_style(t, "", ""), t); self.assertEqual(c.follow_style(t, "Remote", ""), t); self.assertEqual(c.follow_style(t, "Narnia", ""), t)
        self.assertIn("\nKind regards,\n", c.follow_style(t, "Germany", ""))
