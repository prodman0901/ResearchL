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
