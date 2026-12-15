"""Unit tests for the reply logic. Synthetic emails only: no network, no sheet, nothing is sent.   python -m unittest discover -s tests -v"""
import os, sys, unittest
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("OPENAI_API_KEY", None)
import reply_core as core, replies

NOW = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)


def msg(text, subject="Re: Application", frm="hr@acme.com", headers=None):
    return {"from": frm, "subject": subject, "text": text, "date": NOW, "message_id": "<in1@acme.com>", "in_reply_to": "<out1@x>", "references": "<out1@x>", "headers": headers or {}}


JOB = {"kind": "job", "row": {"first_sent": "2026-12-15 09:00", "status": "sent"}, "first_name": "Priya", "signoff": "Thanks,\nYatharth", "facts": "Lokal revenue up 20x in 12 months. 23+ A/B tests.", "style": ""}
DEV = dict(JOB, kind="dev")


def ask_with(intent, conf=0.95, date=""):
    return lambda s, u, **k: {"intent": intent, "confidence": conf, "return_date": date, "summary": "x"}


class Policy(unittest.TestCase):
    def d(self, intent, conf=0.95, tags=(), mode="live", auto=core.AUTO_OK_DEFAULT, automated=False):
        return core.decide({"intent": intent, "confidence": conf, "sensitive": list(tags)}, mode, auto, automated)[0]

    def test_table(self):
        self.assertEqual(self.d("ack"), "auto")
        self.assertEqual(self.d("send_resume_again"), "auto")
        self.assertEqual(self.d("confirm_interest"), "auto")
        self.assertEqual(self.d("ack", mode="draft"), "draft")                       # draft mode never auto-sends
        self.assertEqual(self.d("ack", auto="send_resume_again"), "draft")           # not in the allow-list
        self.assertEqual(self.d("ack", conf=0.79), "escalate")                       # below 0.8
        self.assertEqual(self.d("ack", tags=["salary"]), "escalate")                 # sensitive always escalates
        for t in core.SENSITIVE_RES:
            self.assertEqual(self.d("send_resume_again", tags=[t]), "escalate", t)
        for i in ("asks_question", "schedule_call", "offer_or_negotiation", "other"):
            self.assertEqual(self.d(i), "escalate", i)
        self.assertEqual(self.d("not_interested"), "stop")
        self.assertEqual(self.d("ooo_or_later"), "postpone")
        self.assertEqual(self.d("auto_reply"), "ignore")
        self.assertEqual(self.d("ack", automated=True), "ignore")                    # robot headers beat everything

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
        self.assertEqual(core.parse_return_date("back on 2 Feb", today), "2027-02-02")
        self.assertEqual(core.postpone_date("2027-01-05", today), "2027-01-06")
        self.assertEqual(core.postpone_date("", today), (today + timedelta(days=14)).isoformat())
        self.assertEqual(core.postpone_date("2020-01-01", today), (today + timedelta(days=14)).isoformat())     # past dates are ignored


class Handle(unittest.TestCase):
    def test_ack_draft_vs_live(self):
        m = msg("Thank you, noted.")
        p = replies.handle(m, JOB, "draft", ask=ask_with("ack"), now=NOW)
        self.assertEqual((p["action"], p["status"]), ("draft", "draft"))
        p = replies.handle(m, JOB, "live", ask=ask_with("ack"), now=NOW)
        self.assertEqual((p["action"], p["status"]), ("auto", "send now"))
        self.assertIn("Hi Priya", p["draft"]); self.assertEqual(p["row"]["status"], "replied")

    def test_salary_is_escalated_even_if_model_says_ack(self):
        p = replies.handle(msg("Thanks for applying. What is your expected CTC and notice period?"), JOB, "live", ask=ask_with("ack"), now=NOW)
        self.assertEqual((p["action"], p["status"]), ("escalate", "needs you"))
        self.assertEqual(p["row"]["next_action"], "needs you")
        self.assertIn("I will confirm and get back to you", p["draft"])                # holding reply, no guesses

    def test_not_interested_stops_forever(self):
        p = replies.handle(msg("We have filled the role. Please do not contact us again."), JOB, "live", ask=ask_with("not_interested"), now=NOW)
        self.assertEqual(p["action"], "stop"); self.assertEqual(p["row"]["status"], "not_interested"); self.assertEqual(p["draft"], "")

    def test_ooo_postpones_to_stated_date(self):
        p = replies.handle(msg("I am out of office until 5 January 2027.", "Automatic reply: Application", headers={"Auto-Submitted": "auto-replied"}), JOB, "live", ask=ask_with("ooo_or_later", date="2027-01-05"), now=NOW)
        self.assertEqual(p["action"], "ignore")
        self.assertEqual(p["row"]["next_action"], "postpone:2027-01-06")
        self.assertEqual(p["draft"], "")

    def test_robot_never_answered(self):
        for h, f in [({"Auto-Submitted": "auto-generated"}, "hr@acme.com"), ({"Precedence": "bulk"}, "hr@acme.com"), ({}, "no-reply@acme.com"), ({}, "mailer-daemon@x.com")]:
            p = replies.handle(msg("Thanks for applying!", headers=h, frm=f), JOB, "live", ask=ask_with("ack"), now=NOW)
            self.assertEqual(p["action"], "ignore"); self.assertEqual(p["draft"], "")

    def test_low_confidence_escalates(self):
        p = replies.handle(msg("ok"), JOB, "live", ask=ask_with("ack", conf=0.6), now=NOW)
        self.assertEqual(p["action"], "escalate")

    def test_resume_request_attaches_resume_for_jobs_only(self):
        m = msg("Could you please share your resume once more?")
        p = replies.handle(m, JOB, "live", ask=ask_with("send_resume_again"), now=NOW)
        self.assertEqual((p["action"], p["attach_resume"]), ("auto", True))
        p = replies.handle(m, DEV, "live", ask=ask_with("send_resume_again"), now=NOW)
        self.assertEqual(p["action"], "escalate")                                      # dev clients are not routine

    def test_dev_ack_only(self):
        p = replies.handle(msg("Thanks, noted."), DEV, "live", ask=ask_with("ack"), now=NOW)
        self.assertEqual(p["action"], "auto")
        p = replies.handle(msg("Are you still interested?"), DEV, "live", ask=ask_with("confirm_interest"), now=NOW)
        self.assertEqual(p["action"], "escalate")

    def test_draft_mode_never_sends(self):
        for intent in ("ack", "send_resume_again", "confirm_interest"):
            p = replies.handle(msg("hello"), JOB, "draft", ask=ask_with(intent), now=NOW)
            self.assertNotEqual(p["action"], "auto")

    def test_model_cannot_invent_numbers(self):
        bad = lambda s, u, **k: {"body": "Hi Priya, I grew revenue 45x and cut costs 80%.\n\nThanks,\nYatharth"} if "body" in s or "reply" in s.lower() and "Return JSON {\"body\"" in s else {"intent": "ack", "confidence": .95}
        def ask(s, u, **k):
            return {"body": "I grew revenue 45x."} if '"body"' in s else {"intent": "ack", "confidence": 0.95, "summary": "x"}
        p = replies.handle(msg("Thanks"), JOB, "live", ask=ask, now=NOW)
        self.assertNotIn("45", p["draft"])                                             # fell back to the template
        def ok(s, u, **k):
            return {"body": "Thank you. In the last role revenue grew 20x in 12 months.\n\nThanks,\nYatharth"} if '"body"' in s else {"intent": "ack", "confidence": 0.95, "summary": "x"}
        self.assertIn("20x", replies.handle(msg("Thanks"), JOB, "live", ask=ok, now=NOW)["draft"])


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

    def run_tri(self, rows, mails, intent="other", date=""):
        core.messages_from = lambda m, addr, since: mails
        return core.triage_rows(rows, lambda r: r["to"], lambda r: True, lambda r: ("me@x.com", "pw"), ask=ask_with(intent, date=date), now=NOW)

    def mail(self, text, auto=False, hrs=None, when=NOW):
        m = msg(text, headers=hrs or ({"Auto-Submitted": "auto-replied"} if auto else {})); m["date"] = when; return m

    def test_no_reply_continues(self):
        r = self.row(); self.run_tri([r], [])
        self.assertEqual(r["status"], "followup2 sent"); self.assertTrue(r["_triaged"])

    def test_not_interested_stops(self):
        r = self.row(); self.run_tri([r], [self.mail("not interested")], "not_interested")
        self.assertEqual((r["status"], r["next_action"], r["reply_class"]), ("not_interested", "stop", "not_interested"))

    def test_ooo_postpones(self):
        r = self.row(); self.run_tri([r], [self.mail("back on 5 Jan 2027", auto=True)], "ooo_or_later", "2027-01-05")
        self.assertEqual((r["status"], r["next_action"]), ("followup2 sent", "postpone:2027-01-06"))

    def test_person_replied_goes_to_engine(self):
        r = self.row(); self.run_tri([r], [self.mail("Please send details")], "asks_question")
        self.assertEqual((r["status"], r["next_action"], r["reply_class"]), ("replied", "engine", "interested_asks_info"))

    def test_robot_ack_does_not_stop_chain(self):
        r = self.row(); self.run_tri([r], [self.mail("We received your mail", auto=True)], "auto_reply")
        self.assertEqual((r["status"], r["next_action"], r["reply_class"]), ("followup2 sent", "", "auto_reply_or_bounce"))

    def test_only_old_reply_after_postpone_continues(self):
        r = self.row(reply_at="2026-12-19 09:00", next_action="postpone:2026-12-19", reply_class="ooo_or_later")
        old = self.mail("back soon", auto=True, when=NOW - timedelta(days=2))
        self.run_tri([r], [old]); self.assertEqual((r["status"], r["next_action"]), ("followup2 sent", ""))

    def test_early_states_untouched_and_no_model_means_old_behaviour(self):
        r = self.row(status="followup1 sent"); self.assertEqual(self.run_tri([r], [self.mail("hi")]), 0)
        os.environ.pop("OPENAI_API_KEY", None)
        self.assertEqual(core.triage_rows([self.row()], lambda r: r["to"], lambda r: True, lambda r: ("me@x.com", "pw")), 0)


class Schedule(unittest.TestCase):
    def test_postpone_blocks_followup_until_date(self):
        os.environ.setdefault("SMTP_USER", "x@y.com"); os.environ.setdefault("SMTP_APP_PASSWORD", "x")
        import mailer
        today = datetime.now(timezone.utc)
        r = {"status": "followup2 sent", "first_sent": (today - timedelta(days=10)).strftime("%Y-%m-%d %H:%M"), "next_action": ""}
        self.assertEqual(mailer.next_followup(r), ("f3", 3))
        r["next_action"] = "postpone:" + (today + timedelta(days=5)).strftime("%Y-%m-%d")
        self.assertIsNone(mailer.next_followup(r))
        r["next_action"] = "postpone:" + (today - timedelta(days=1)).strftime("%Y-%m-%d")
        self.assertEqual(mailer.next_followup(r), ("f3", 3))
        self.assertEqual(mailer.status_text({"status": "not_interested"}), "Not interested (stopped)")
        self.assertEqual(mailer.LOG_HEADER[-3:], ["reply_class", "reply_at", "next_action"])


if __name__ == "__main__":
    unittest.main()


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
        lines = [("tone", "Direct and warm, short sentences."),
                 ("how_he_answers", "says I will share the detailed product roadmap document by tomorrow evening"),
                 ("tone", "reach me on priya@acme.com"), ("tone", "see https://x.com/a")]
        keep, dropped = rl.validate_guide(lines, src)
        self.assertEqual([t for _, t in keep], ["Direct and warm, short sentences."]); self.assertEqual(dropped, 3)

    def test_distil_flattens_sections(self):
        import reply_learn as rl
        out = rl.distil(["a b c"], ["d e f"], ask=lambda s, u, **k: {"guide": {"tone": ["warm", "brief"], "avoid": "emojis"}})
        self.assertEqual(out, [("tone", "warm"), ("tone", "brief"), ("avoid", "emojis")])


class WriterGuard(unittest.TestCase):
    def test_draft_with_sensitive_or_links_is_discarded(self):
        sign = "Thanks,\nYatharth"
        for bad in ("I can join in 30 days and my expected CTC is flexible.", "Happy to talk tomorrow, I am available at 4pm.", "See my work at https://example.com/me", "Write to me at me@example.com"):
            body, used = core.write_reply("ack", "Thanks", "Priya", sign, "Lokal 20x", ask=lambda s, u, **k: {"body": bad + "\n\n" + sign})
            self.assertFalse(used, bad); self.assertIn("Thank you for the update", body)
        body, used = core.write_reply("ack", "Thanks", "Priya", sign, "Lokal 20x", ask=lambda s, u, **k: {"body": "Thank you, that is helpful.\n\n" + sign})
        self.assertTrue(used)


class Env(unittest.TestCase):
    def test_blank_variable_means_default(self):
        os.environ["X_TEST_N"] = ""; self.assertEqual(core.env_int("X_TEST_N", 20), 20)
        os.environ["X_TEST_N"] = "7"; self.assertEqual(core.env_int("X_TEST_N", 20), 7)
        os.environ["X_TEST_N"] = "abc"; self.assertEqual(core.env_int("X_TEST_N", 20), 20)


class FakeIMAP:
    def uid(self, cmd, *a):
        if cmd == "SEARCH":
            return "OK", [b"11 12 13"]
        hdr = lambda i, frm, irt="": (f"{i} (UID {i} BODY[HEADER.FIELDS (FROM)] {{10}}".encode(), f"From: {frm}\r\nSubject: s\r\nMessage-ID: <m{i}@x>\r\n{('In-Reply-To: ' + irt + chr(13) + chr(10)) if irt else ''}".encode())
        return "OK", [hdr(11, "A <hr@acme.com>"), b")", hdr(12, "News <news@spam.com>"), b")", hdr(13, "Z <z@other.com>", "<out1@x>"), b")"]
    def logout(self): pass


class Scan(unittest.TestCase):
    def test_batch_scan_matches_only_our_threads(self):
        import replies
        real = core.connect; core.connect = lambda u, p: FakeIMAP()
        try:
            tgt1 = {"kind": "job", "row": {}, "addr": "hr@acme.com", "account": "me@x.com", "msgid": "<out0@x>"}
            tgt2 = {"kind": "job", "row": {}, "addr": "other@z.com", "account": "me@x.com", "msgid": "<out1@x>"}
            found, seen = replies.scan("me@x.com", "pw", {"hr@acme.com": tgt1}, {"<out1@x>": tgt2}, NOW)
        finally:
            core.connect = real
        self.assertEqual(seen, 3)
        self.assertEqual(sorted(x[1] for x in found), [b"11", b"13"])      # the newsletter (12) matched nothing and was dropped
