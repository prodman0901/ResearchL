import re
import feedparser
from rssjobs import classify, extract, normalize

FEED = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Acme: Senior Product Manager (Payments)</title><link>https://example.com/j/1?utm_source=x</link><description>Bengaluru, hybrid. 4-7 years experience.</description></item>
<item><title>We are hiring a Product Manager at Zeta - LinkedIn</title><link>https://www.google.com/url?rct=j&amp;url=https%3A%2F%2Fwww.linkedin.com%2Fposts%2Fabc-activity-7539000000000000000-xx&amp;ct=ga</link><description>Mumbai</description></item>
<item><title>Open to work: product manager looking for a new role</title><link>https://example.com/j/3</link><description>hire me</description></item>
<item><title>Acme layoffs hit product team</title><link>https://example.com/n/4</link><description>news</description></item>
</channel></rss>"""
F = {"name": "t", "kind": "alerts"}


def items():
    return [normalize.entry(e, F) for e in feedparser.parse(FEED).entries]


def test_normalize_unwraps_and_strips_tracking():
    a, b, *_ = items()
    assert a["link"] == "https://example.com/j/1"
    assert b["link"].startswith("https://www.linkedin.com/posts/abc-activity-")


def test_classifier():
    its = items()
    its[0]["kind"] = "feed"                     # a job-board feed: every entry is already a listing
    ok = [classify.is_job(i)[0] for i in its]
    assert ok == [True, True, False, False]


def test_extract():
    a, b, *_ = items()
    x = extract.extract(a)
    assert x["company"] == "Acme" and "Senior Product Manager" in x["role"] and "Bengaluru" in x["location"] and x["exp"].startswith("4")
    assert extract.extract(b)["company"] == "Zeta"


def test_non_pm_titles_rejected():
    for title in ["Senior Technical Program Manager", "Project Manager - AI Launch Manager", "Product Marketing Operations Manager | UK", "Product Designer"]:
        assert not classify.is_job({"title": title, "text": "", "kind": "feed"})[0], title
    assert classify.is_job({"title": "Senior Product Manager, Growth", "text": "", "kind": "feed"})[0]


def test_mixed_pm_and_associate_post_is_not_junior():
    from roles import excluded
    assert not excluded("WE ARE HIRING | PRODUCT MANAGER & ASSOCIATE PRODUCT MANAGER | BANGALORE")
    assert excluded("We are hiring: Associate Product Manager at Haber, Pune.")
    assert excluded("Hiring Product Manager intern")
    assert excluded("WE ARE HIRING | ASSISTANT PRODUCT MANAGER - Associate Product Manager")


# ---- LinkedIn post intelligence ----------------------------------------------------------------------------------------
from rssjobs import posts as lp

U = "https://www.linkedin.com/posts/x-activity-7539595286143356928-ab"
WORKINDIA = ("5 roles. WorkIndia is hiring in Bangalore. #Engineering Apply here https://lnkd.in/dQUHxjN8 \u2022 SDE-II (3\u20135 yrs): own features "
             "#Product I Apply here https://lnkd.in/dgdm5dGb \u2022 PM-II (3\u20135 yrs): drive monetisation #Product Design | Apply here https://lnkd.in/dz_Q7c7D \u2022 Product Designer (3\u20136 yrs)")


def test_one_post_many_jobs_each_with_its_own_apply_link():
    p = lp.parse(U, WORKINDIA)
    assert p["is_hiring"] and p["post_type"] == "multi_role_hiring"
    by = {j["role"]: j for j in p["jobs"]}
    assert set(by) >= {"SDE-II", "PM-II", "Product Designer"}
    assert by["PM-II"]["application_url"].endswith("dgdm5dGb") and by["SDE-II"]["application_url"].endswith("dQUHxjN8")
    assert [j["role"] for j in p["jobs"] if lp.relevant(j)] == ["PM-II"]


def test_intent_not_fixed_phrases():
    assert lp.parse(U, "I'm hiring! We're looking for a talented Product Strategy leader to join our Connected Customer Experience team.")["is_hiring"]
    assert lp.parse(U, "We're looking to expand our Product team in Bengaluru.")["is_hiring"]
    assert lp.parse(U, "Product Manager wanted. Share your updated CV at a@b.com")["is_hiring"]


def test_non_hiring_posts_are_stored_but_not_hiring():
    for t in ["Inference built for people. Our latest report explores five steps your organization can take to prepare for AI.",
              "Open to work: product manager looking for a new role"]:
        assert not lp.parse(U, t)["is_hiring"]


def test_application_fields_and_lnkd_links():
    p = lp.parse(U, "We're hiring a Product Manager. Apply here https://lnkd.in/aaa . Also read https://lnkd.in/zzz about us. Email jobs@acme.com")
    a = p["application"]
    assert a["application_url"] == "https://lnkd.in/aaa" and "https://lnkd.in/zzz" in a["other_urls"] and a["application_email"] == "jobs@acme.com" and a["application_method"] == "email"


def test_roundup_one_job_per_company_and_hashtags_and_dedupe(tmp_path):
    t = "Remote Product Manager opportunity! Company: Figma Salary: $1 Apply here: https://lnkd.in/a Company: Dropbox Apply here: https://lnkd.in/b #Hiring #RemoteJobs"
    p = lp.parse(U, t)
    assert p["post_type"] == "job_roundup" and [j["company"] for j in p["jobs"]] == ["Figma", "Dropbox"] and "hiring" in p["hashtags"]
    from rssjobs import db
    c = db.connect(str(tmp_path / "t.db"))
    assert db.store_post(c, p) == "new" and db.store_post(c, p) == "duplicate"
    assert c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 2


def test_post_inbox_link_pattern():
    import post_inbox as pi
    t = "check this https://lnkd.in/p/dgWagfNA?x=1 and https://www.linkedin.com/posts/a-b_c-activity-7539595286143356928-IAvu/ ok"
    assert [m.group(0) for m in pi.URL.finditer(t)][0].startswith("https://lnkd.in/p/dgWagfNA")
    assert len(pi.URL.findall(t)) == 2


def test_post_hunt_rotation_covers_the_bank_and_slots_differ():
    from datetime import datetime, timezone
    import post_hunt as h
    a = h.slice_for(datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc), 4); b = h.slice_for(datetime(2026, 12, 19, 10, 30, tzinfo=timezone.utc), 4)
    assert len(a) == 4 and not set(a) & set(b) and all("site:linkedin.com/posts" in q for q in a)


def test_bing_redirect_is_decoded():
    import base64, browser_search as bs
    u = "https://www.linkedin.com/posts/x-activity-7539595286143356928-ab"
    assert bs._real("https://www.bing.com/ck/a?!&&p=1&u=a1" + base64.urlsafe_b64encode(u.encode()).decode().rstrip("=") + "&ntb=1") == u


def test_hunt_queries_are_product_role_india_queries():
    import post_hunt as h
    b = h.bank()
    assert len(b) > 800 and len(set(b)) == len(b)
    assert all("site:linkedin.com/posts" in q and "product" in q.lower() for q in b)
    assert not any(re.search(r"\b(intern|associate|director|head of|vp)\b", q, re.I) for q in b)
    assert not any(re.search(r'pharma|life ?sciences|biotech', q, re.I) for q in b) and any('quick commerce' in q for q in b) and any('Bengaluru' in q for q in b) and any('"3-6 years"' in q for q in b) and any("fintech" in q for q in b)


def test_assistant_pm_is_junior_and_pharma_senior_posts_fail_the_check():
    from roles import excluded, PHARMA_RE, too_senior
    assert excluded("WE ARE HIRING | ASSISTANT PRODUCT MANAGER \u2013 SCHOOL EDUCATION")
    assert not excluded("PRODUCT MANAGER & ASSOCIATE PRODUCT MANAGER | BANGALORE")
    assert PHARMA_RE.search("Product Manager | Cadila Pharmaceuticals | Ahmedabad")
    assert too_senior("Product Manager 7\u201310 Years") and not too_senior("Product Manager 5+ Years") and not too_senior("Product Manager 3\u20136 Years")


def test_hashtag_bank_and_host_filter():
    import post_hunt as h, browser_search as bs
    tb = h.tag_bank()
    assert len(tb) > 1000 and len(set(tb)) == len(tb) and all(q.startswith("#") and "site:linkedin.com/posts" in q for q in tb)
    assert not any(re.search(r"pharma|biotech|life ?sciences", q, re.I) for q in tb) and any("#bangalorejobs" in q for q in tb) and any("#fintech" in q for q in tb)
    assert bs.KEEP.search("https://www.linkedin.com/posts/a-b_c-activity-7539595286143356928-ab")
    assert bs.KEEP.search("https://in.linkedin.com/posts/a-b_c-activity-7539595286143356928-ab")
    assert not bs.KEEP.search("https://ru.linkedin.com/posts/a-b_c-activity-7539595286143356928-ab")


def test_every_indian_city_is_covered():
    import india, post_hunt as h, tracker
    for c in ["Kochi", "Coimbatore", "Guwahati", "Jaipur", "Bhubaneswar", "Chandigarh", "Lucknow", "Dehradun", "Mysuru", "Visakhapatnam"]:
        assert india.INDIA_RE.search(f"Hiring a Product Manager in {c}"), c
        assert any(c in q for q in h.bank()), ("text bank", c)
    tb = " ".join(h.tag_bank())
    assert all(t in tb for t in ["#kochijobs", "#jaipurjobs", "#coimbatorejobs", "#guwahatijobs", "#bangalorejobs"])
    kws = tracker.load_keywords()
    assert any("Kochi" in k for k in kws) and any(k.startswith("#hiring #productmanager #jaipurjobs") for k in kws)


def test_dev_hunt_queries_and_classification():
    import dev_hunt as dh, devleads
    from datetime import datetime, timezone
    b = dh.bank()
    assert len(b) > 25 and all("site:linkedin.com/posts" in q for q in b) and len(set(b)) == len(b)
    a = dh.slice_for(datetime(2026, 12, 20, 10, tzinfo=timezone.utc)); c = dh.slice_for(datetime(2026, 12, 20, 11, tzinfo=timezone.utc))
    assert len(a) == 6 and not set(a) & set(c)
    pit = devleads.pitches()
    l = devleads.lead("LinkedIn post", "Priya S. We are looking for a development partner to build our MVP and an AI agent for our SaaS. DM me.", "https://www.linkedin.com/posts/x-activity-7539595286143356928-ab")
    assert devleads.classify(l, pit)
    assert dh.SEEKER.search("Open to work: freelance developer, dm me for projects")


def test_no_email_on_saturday_and_sunday_ist(monkeypatch):
    from datetime import datetime, timezone
    import workday
    monkeypatch.delenv("NO_WEEKEND_SEND", raising=False); monkeypatch.delenv("WEEKEND_DAYS", raising=False)
    utc = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    assert not workday.is_weekend(utc("2026-12-18 12:00"))       # Friday
    assert not workday.is_weekend(utc("2026-12-18 18:00"))       # Friday 23:30 IST
    assert workday.is_weekend(utc("2026-12-18 18:30"))           # Saturday 00:00 IST
    assert workday.is_weekend(utc("2026-12-19 12:00")) and workday.is_weekend(utc("2026-12-20 12:00"))
    assert workday.is_weekend(utc("2026-12-20 18:00"))           # Sunday 23:30 IST
    assert not workday.is_weekend(utc("2026-12-20 18:30"))       # Monday 00:00 IST
    monkeypatch.setenv("NO_WEEKEND_SEND", "false")
    assert not workday.is_weekend(utc("2026-12-19 12:00"))


def test_dev_pitches_follow_the_seven_catalit_services():
    import dev_send, devleads
    pit = devleads.pitches()
    cls = lambda t: devleads.classify(devleads.lead("LinkedIn post", t, "u"), pit)
    assert cls("We need a digital transformation partner to modernize our legacy systems") == "digital_transformation"
    assert cls("Looking for a vendor for an e-governance portal, formal procurement via RFP") == "gov_tech"
    assert cls("Need bespoke software built around our processes") == "custom_software"
    assert cls("We want a new mobile app and website redesign") == "web_mobile"
    assert cls("Looking for a development partner to build our SaaS MVP") == "saas_build"
    assert cls("Need an AI agent with RAG on our internal tools") == "agents_mcp"
    for k in ("custom_software", "web_mobile", "saas_build", "product_strategy", "digital_transformation", "gov_tech", "agents_mcp"):
        assert k in dev_send.PITCH
    assert "built around your processes" in dev_send.PITCH["custom_software"][0] and "scalable product" in dev_send.PITCH["saas_build"][0]


def test_dev_email_is_catalit_only_hyperlinked_and_personal():
    import dev_send, dev_email, reply_core
    me = dev_send.ident()
    assert me["DEV_COMPANY"] == "Catalit AI" and me["DEV_PORTFOLIO"].startswith("https://prodman0901.github.io/catalitai")
    lead = dict(pitch="agents_mcp", name="Anna Berg", company="Acme", signal="AI assistant for our payments team", source="HN hiring", country="Germany")
    subj, body = dev_send.first_email(lead, me)
    plain, html = dev_email.render(reply_core.localize(body, "Germany"))
    assert "Acme" in subj and plain.startswith("Dear Anna,")
    assert 'href="https://prodman0901.github.io/catalitai"' in html
    assert re.search(r"we have done|we have delivered|work of ours includes", plain) and "Anaflux" not in plain and "access control" in plain
    assert html.count("href=") == html.count('href="https://prodman0901.github.io/catalitai"')       # the Catalit link is the only link
    low = (plain + html).lower()
    assert "linkedin" not in low and "lokal" not in low and "product manager" not in low
    assert dev_email.dress(__import__("mailer").EmailMessage(), plain, html, "catalit.global@gmail.com")["From"] == "Catalit AI <catalit.global@gmail.com>"
    t_subj, t_body = dev_send.first_email(dict(pitch="tender_eoi", name="", company="", signal="Supply of web portal", source="Tender portal India", country="India"), me)
    assert "logistics" not in t_body.lower() and t_subj.startswith("Expression of interest")


def test_dev_email_centres_on_the_requirement_and_filters_non_fits():
    import dev_send, dev_email, reply_core
    me = dev_send.ident()
    job = dict(pitch="data_pipeline", name="", company="SumUp", signal="Analytics Engineer - Global Fraud Prevention. About the team", source="Arbeitnow DE", country="Germany")
    s, b = dev_send.first_email(job, me)
    b = dev_email.fix_greeting(reply_core.localize(b, "Germany"), "Germany")
    assert "Analytics Engineer" in s and "fraud" in b.lower() and b.startswith("Dear Sir or Madam,") and "putting AI into production" not in b
    assert dev_email.fit(job)
    assert not dev_email.fit(dict(pitch="automation", company="UiPath", signal="Commercial Account Executive. Life at UiPath", source="RemoteOK"))
    assert not dev_email.fit(dict(pitch="tender_eoi", company="x", signal="Access to Information", source="Tender portal Seychelles"))
    assert dev_email.fit(dict(pitch="tender_eoi", company="x", signal="Supply of a web portal for the ministry", source="Tender portal India"))


def test_dev_email_never_quotes_the_company_name_as_a_role():
    import dev_send, dev_email
    me = dev_send.ident()
    yc = dict(pitch="saas_build", name="", company="Amplitude", signal="Amplitude. Digital Analytics Platform Since graduating from YC", source="YC hiring", country="")
    assert dev_email.title_of(yc) == ""
    s, b = dev_send.first_email(yc, me)
    assert "hiring an Amplitude" not in b and "your Amplitude role" not in s and ("Y Combinator" in b or "YC jobs board" in b)


def test_product_leaders_parse_pattern_and_guard():
    import product_leaders as pl
    r = {"title": "Jane Doe - Head of Product - Acme Payments | LinkedIn", "text": "Jane Doe Head of Product at Acme Payments Bengaluru"}
    assert pl.parse_profile(r, "Acme Payments") == ("Jane Doe", "Head of Product - Acme Payments")
    assert pl.parse_profile({"title": "Raj K - Software Engineer - Acme | LinkedIn", "text": "acme"}, "Acme") is None
    assert pl.parse_profile(r, "Globex") is None                                     # a different company
    assert pl.pattern_for("acme.com", ["priya.nair@acme.com", "careers@acme.com", "hr@acme.com"]) == "first.last"
    assert pl.pattern_for("acme.com", ["careers@acme.com", "info@acme.com"]) is None        # generic inboxes are never evidence
    import email_format as ef
    assert ef.build("Jane Doe", "acme.com", "first.last") == "jane.doe@acme.com" and ef.build("Jane Doe", "acme.com", "flast") == "jdoe@acme.com"
    assert ef.build("Jane Doe", "acme.com", None) == ""
    assert ef.from_text("Most common email format is {first}.{last}@acme.com", "acme.com") == "first.last" and ef.from_text("random", "acme.com") is None
    assert pl.parse_profile({"title": "Anil K - Head of Talent Acquisition - Acme | LinkedIn", "text": "acme"}, "Acme")


def test_learn_headlines_rank_groups_and_ignore_tiny_ones():
    import learn
    rows = [["city", "Pune", 40, 8, 20.0, 3, 7.5, 1.9], ["city", "Mumbai", 50, 2, 4.0, 0, 0.0, 0.5], ["city", "Kochi", 3, 3, 100.0, 1, 33.0, 1.0], ["role type", "Senior Product Manager", 30, 6, 20.0, 2, 6.6, 1.6]]
    out = learn.headlines([200, 20, 5], rows)
    assert "Overall: 200 first emails sent, 20 people wrote back (10.0%), 5 showed interest." in out[0]
    assert any("best Pune" in x and "weakest Mumbai" in x for x in out) and not any("Kochi" in x for x in out)      # 3 sent: not ranked


def test_more_sources_module_imports_and_lists_google_jobs():
    import more_sources                                   # a bad import order here silently disabled Google Jobs and every extra source
    assert "google_jobs" in [n for n, _ in more_sources.SOURCES] and more_sources.INDIA_OR_REMOTE.search("Pune, Maharashtra")


def test_product_leaders_parse_real_search_result_shapes():
    import product_leaders as pl
    r = {"title": "LinkedIn https://in.linkedin.com \u203a in \u203a rahul9b71 Rahul Sharma - VP, Product @Abhibus (Bus Vertical @ixigo ... | Linkedin", "text": ""}
    assert pl.parse_profile(r, "Abhibus") == ("Rahul Sharma", "VP, Product @Abhibus (Bus Vertical @ixigo ...")
    r2 = {"title": "Linkedin https://in.linkedin.com \u203a in \u203a kriti-nayak-b03206212 Kriti Nayak - Talent Acquisition Executive at NetConnect ...", "text": ""}
    assert pl.parse_profile(r2, "NetConnect")[0] == "Kriti Nayak"
    assert pl.parse_profile({"title": "Linkedin https://in.linkedin.com \u203a in \u203a x Jo Li - Talent Intern at NetConnect | LinkedIn", "text": ""}, "NetConnect") is None
    assert pl.parse_profile({"title": "Linkedin https://in.linkedin.com \u203a in \u203a y Ann Roy - Performance & Growth Marketing at NetConnect", "text": ""}, "NetConnect") is None


def test_nothing_is_emailed_before_eight_in_the_morning_ist(monkeypatch):
    import workday
    from datetime import datetime, timezone
    monkeypatch.setenv("SEND_WINDOW_IST", "8-21")
    assert workday.before_send_window(datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc))          # 06:30 IST
    assert not workday.before_send_window(datetime(2026, 12, 22, 2, 30, tzinfo=timezone.utc))     # 08:00 IST
    assert not workday.before_send_window(datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc))     # 20:30 IST
    assert workday.before_send_window(datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc))        # 21:00 IST: closed for the night


def test_dev_send_priority_tender_then_community_then_funding_then_stale_then_hiring():
    import dev_email as de
    order = [de.send_rank("Tender portal India", "tender_eoi"), de.send_rank("Reddit r/startups"), de.send_rank("Show HN"), de.send_rank("LinkedIn post"),
             de.send_rank("Funding Inc42"), de.send_rank("Stale job"), de.send_rank("HN hiring"), de.send_rank("YC hiring"), de.send_rank("Jobicy")]
    assert order == sorted(order) and [order[0], order[1], order[4], order[5], order[6]] == [0, 1, 2, 3, 4]
    assert de.send_rank("UK tender", "automation") == 0 and de.send_rank("Partner directory") == 5


def test_strict_pm_title_blocks_analysts_owners_and_growth_managers():
    from roles import strict_pm_title as ok
    assert ok("Product Manager") and ok("Senior Product Manager") and ok("Technical Product Manager") and ok("AI Product Manager") and ok("Product Manager / Power BI Expert") and ok("PM-II") and ok("Product Owner") and ok("Senior Product Owner")
    assert not ok("Product Analyst") and not ok("Associate Product Owner") and not ok("Growth Manager") and not ok("Product Designer") and not ok("Data Analyst") and not ok("Associate Product Manager")
    assert not ok("Product Marketing Manager") and not ok("Program Manager")


def test_catalit_warm_up_ramp_and_varied_wording():
    import dev_email as de, dev_send
    assert [de.warm_cap(f"2026-12-{d}") for d in (21, 22, 23, 24, 25, 26, 27, 28, 29, 30)] == [0, 5, 8, 12, 16, 20, 25, 30, 35, 40]
    me = dev_send.ident()
    a = dev_send.first_email(dict(pitch="saas_build", company="A", email="a@a.com", signal="x", source="HN hiring"), me)
    b = dev_send.first_email(dict(pitch="saas_build", company="B", email="b@b.com", signal="x", source="HN hiring"), me)
    texts = {dev_send.first_email(dict(pitch="saas_build", company="C", email=f"u{i}@c.com", signal="Looking for a developer to build our marketplace MVP for local artisans", source="Reddit r/startups"), me)[1] for i in range(12)}
    assert len(texts) >= 4                                            # the same message is never sent twice


def test_dev_email_layout_short_paragraphs_bold_words_and_indented_quote():
    import dev_send, dev_email, reply_core
    me = dev_send.ident()
    for lead in (dict(pitch="saas_build", name="Priya Nair", company="Loop", signal="We are building a marketplace for logistics and need a founding engineer to ship the MVP fast", source="Reddit r/startups", country="India", email="p@loop.in"),
                 dict(pitch="data_pipeline", name="", company="SumUp", signal="Analytics Engineer - Global Fraud Prevention. About the team", source="Arbeitnow DE", country="Germany", email="b@sumup.com"),
                 dict(pitch="tender_eoi", name="", company="", signal="Supply of a web portal for the ministry", source="Tender portal India", country="India", email="t@gov.in")):
        subj, body = dev_send.first_email(lead, me)
        plain, html = dev_email.render(reply_core.localize(body, lead["country"]))
        assert "**" not in plain and "<strong>" in html and html.count("<p ") >= 6
        body_paras = [p for p in plain.split("\n\n") if not re.match(r"(Hi|Hello|Dear|Thanks|Kind regards|Best)", p)]
        assert all(len(p) <= 175 for p in body_paras), [len(p) for p in body_paras]            # two lines at most
        assert "\n\n\n" not in plain
    q = dev_send.first_email(dict(pitch="saas_build", name="P", company="Loop", signal="We are building a marketplace for logistics and need a founding engineer to ship the MVP fast", source="Reddit r/startups", country="", email="p@loop.in"), me)[1]
    assert "    \u201cWe are building" in dev_email.render(q)[0] and "border-left" in dev_email.render(q)[1]
