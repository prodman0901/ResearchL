"""Apify post filter checked against the real posts you shared: only India + an apply-worthy PM role passes."""
from datetime import datetime, timezone, timedelta
import apify_posts as ap

U = "https://www.linkedin.com/posts/x-activity-7539595286143356928-ab"


def item(text, name="Someone"):
    return {"content": text, "linkedinUrl": U, "author": {"name": name, "linkedinUrl": "https://www.linkedin.com/in/x"}}


GOOD = {
    "hitwicket": "\U0001F680 We're Hiring | Product Managers at Hitwicket (Metasports Interactive)! we're looking for Product Managers with 3-6 years of experience who are excited to build, scale, and shape the future of mobile gaming. #hiring #productmanager #hyderabadjobs #hitwicket Share your updated CV at himandri@hitwicket.com",
    "snigdha": "We're Hiring | Product Manager. Position: Product Manager Experience: 3\u20136 Years Location: Mumbai Joining: Immediate Joiners Preferred. Interested candidates can share their updated CV at snigdha@buzzhire.in",
    "workindia": "5 roles. WorkIndia is hiring in Bangalore. #Engineering Apply here https://lnkd.in/dQUHxjN8 \u2022 SDE-II (3\u20135 yrs) #Product I Apply here https://lnkd.in/dgdm5dGb \u2022 PM-II (3\u20135 yrs): drive monetisation",
    "fibe": "We're Hiring | Product Manager | Fibe.India (Formerly EarlySalary) Fibe is looking for a passionate Product Manager to join us in Pune. 2\u20134 years of experience. MBA from a Tier I/Tier II institute.",
}
BAD = {
    "no_place": "We're Hiring: Product Manager \u2013 Digital & AI Transformation Qualification: IIT Graduate Experience: 2\u20133 years Share your updated CV at anjali@theplacementdrive.com",
    "roundup_us": "Remote Product Manager opportunity! Company: Figma Salary: $169K Apply here: https://lnkd.in/ePp5kK-9 Company: Dropbox Apply here: https://lnkd.in/g4PWJAW6 #Hiring #RemoteJobs",
    "bcg_abroad": "We're hiring Product Managers at BCG X across our core offices in the US, UK, and Germany. DM me for an internal referral link.",
    "not_pm": "We're hiring a Chief of Staff in Noida (Work From Office). 6-8 years. Work closely with founders.",
    "product_designer": "We're hiring a Senior Product Designer in Bangalore. 5-8 YOE. Apply here https://lnkd.in/g7h4awXZ",
    "announcement": "Inference built for people. Our latest report explores five steps your organization can take to prepare for AI in India.",
    "seeker": "Open to work: product manager in Bangalore looking for a new role. #opentowork",
    "head_role": "We're Hiring | Head of Product Innovation \u2013 FMCG / CPG, Bangalore. Product Innovation Head with deep expertise.",
}


def test_good_posts_pass():
    for k, t in GOOD.items():
        ok, P, rel = ap.check(item(t))
        assert ok and rel, k
    ok, P, rel = ap.check(item(GOOD["workindia"]))
    assert [j["role"] for j in rel] == ["PM-II"]


def test_bad_posts_are_dropped(monkeypatch):
    monkeypatch.setenv("APIFY_NO_CITY", "no")                      # the strict mode: a post must name an Indian place
    for k, t in BAD.items():
        assert not ap.check(item(t))[0], k


def test_query_plan_ranks_by_yield_and_rests_silent_queries(monkeypatch):
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    day = lambda n: (now - timedelta(days=n)).strftime("%Y-%m-%d")
    st = {"strong": ["strong", "5", "100", "30", day(1)], "weak": ["weak", "5", "100", "2", day(1)],
          "silent_recent": ["silent_recent", "4", "80", "0", day(2)], "silent_old": ["silent_old", "4", "80", "0", day(10)]}
    monkeypatch.setattr(ap, "_load", lambda sp: st)
    order = ap.plan(object(), ["weak", "new_q", "silent_recent", "strong", "silent_old"], limit=10, now=now)
    assert order[0] == "new_q" and order.index("strong") < order.index("weak") and "silent_recent" not in order and "silent_old" in order


def test_daily_apify_cap_counts_every_run_of_the_ist_day():
    import apify_posts as ap

    class Tab:
        def __init__(self, rows): self.rows = rows
        def get_all_values(self): return self.rows

    class SP:
        def __init__(self, rows): self.t = Tab(rows)
        def worksheet(self, name): return self.t
    today = ap._today_ist()
    sp = SP([["date_ist", "time_utc", "usd", "run"], [today, "01:00", "0.50", "x"], [today, "02:00", "0.60", "y"], ["2000-01-01", "01:00", "9", "old"]])
    assert round(ap.spent_today(sp), 2) == 1.10 and round(ap.remaining_today(sp), 2) == 0.10      # the old day does not count
    assert ap.remaining_today(SP([["h"], [today, "01:00", "1.50", "z"]])) == 0.0


def test_city_free_searches_keep_posts_that_name_no_place_but_not_ones_abroad(monkeypatch):
    monkeypatch.setenv("APIFY_NO_CITY", "yes")
    ok = item("We are hiring! Product Manager. 4-6 years of experience in B2B SaaS. CTC up to 40 LPA, immediate joiners. Apply: careers@acme.com")
    assert ap.check(ok)[0]
    no_evidence = item("We are hiring! Product Manager. 4-6 years of experience in B2B SaaS. Apply: careers@acme.com")
    assert not ap.check(no_evidence)[0]                                       # no Indian place or wording: not kept
    abroad = item("We are hiring! Product Manager in London. 4-6 years of experience in B2B SaaS. CTC 40 LPA. Apply: careers@acme.com")
    assert not ap.check(abroad)[0]


def test_never_run_queries_keep_the_order_they_were_given(monkeypatch):
    monkeypatch.setattr(ap, "_load", lambda sp: {})
    qs = ['"we\'re hiring" "product manager"', 'hiring "senior product manager" India', "zzz last", "aaa second"]
    assert ap.plan(object(), qs, limit=4) == qs
