"""Catalit AI outreach to dev leads: personalised, country-aware, crisp, every link a real hyperlink. Rule-based (no model).
Speaks as Catalit AI only: no job context, no personal LinkedIn. Only real, verifiable projects are named (from the Catalit site)."""
import html as _html, os, re

SITE = "https://prodman0901.github.io/catalitai"
CO = "Catalit AI"

CATALIT_FACTS = ("Catalit AI is a technology and product engineering company: AI solutions, custom software, web and mobile apps, SaaS and MVPs, product strategy and "
                 "go-to-market, digital transformation, government technology. Delivered work: Verte (website), Scan2Fit (product), Anaflux (ETL tool moving data between "
                 "Anaplan and Fluence); client work in web, mobile apps, ETL and custom software. Never mention anyone's job, employer or personal background.")

# real projects only (Catalit site): key -> (sentence fragment with [[text|url]] link tokens)
VERTE = "[[Verte|https://verte.co.in/]]"
SCAN = "[[Scan2Fit|https://scan2fit.com/]]"
ANAFLUX = "[[Anaflux|https://www.anaplan.com]], an ETL tool that moves data between Anaplan and Fluence"
EXAMPLE = {
    "web_mobile": f"a website for {VERTE} and a mobile app for a product team in Europe",
    "data_pipeline": f"{ANAFLUX}",
    "automation": f"{ANAFLUX}, plus custom software for a business in the Middle East",
    "saas_build": f"{SCAN}, a product we took from idea to launch",
    "custom_software": f"custom software for a business in the Middle East and {SCAN}",
    "product_strategy": f"{SCAN}, a product we took from idea to launch",
    "agents_mcp": f"data-integration work such as {ANAFLUX}, which is the groundwork AI systems depend on",
    "digital_transformation": f"{ANAFLUX}, and custom software replacing manual processes for a Middle East client",
    "gov_tech": f"{VERTE} (web delivery) and {ANAFLUX}",
    "white_label": f"{VERTE} and {ANAFLUX}",
    "ai_media": f"{VERTE} and {SCAN}",
}
for _k, _v in (("fde", "agents_mcp"), ("support_bot", "agents_mcp"), ("website", "web_mobile"), ("app_mvp", "saas_build"), ("tender_eoi", "gov_tech")):
    EXAMPLE[_k] = EXAMPLE[_v]

# one or two lines that show we saw the real risk or opening, by service
INSIGHT = {
    "agents_mcp": "Most internal-AI pilots stall on permissions, not the model: an assistant that can read everything is a data leak waiting to happen, so we design access control before the first prompt.",
    "data_pipeline": "Dashboards usually break upstream: one silent schema change in a source quietly corrupts every number downstream, so we put checks at ingestion, not in the chart.",
    "automation": "Automating a messy process only makes the mess faster; we first map the two or three exceptions that cause most of the rework, then automate around them.",
    "saas_build": "The real MVP risk is rarely the code. It is building the whole product before one paying user exists, so we scope the smallest slice that can charge money within weeks.",
    "custom_software": "Off-the-shelf tools usually fail at the exceptions, which are exactly where your process differs from everyone else's; that is where custom software earns its cost.",
    "web_mobile": "A site or app that is slow on a mid-range phone loses visitors before they read a word, so we build against real-device performance budgets.",
    "product_strategy": "Roadmaps tend to fail at sequencing: the feature everyone asks for is rarely the one that unlocks the next customer or funding milestone.",
    "digital_transformation": "Legacy migrations fail at cutover, not design, so we run old and new in parallel and operations never stop.",
    "gov_tech": "Public-sector bids are lost more often on eligibility and registration paperwork than on price, so we check those first.",
    "white_label": "The quiet risk in delivery contracts is capacity: teams that reserve engineers before the award, not after, avoid the late-stage scramble.",
    "ai_media": "Content volume without a brand-consistency check erodes trust faster than it builds reach, so every output goes through a review step.",
}
for _k, _v in (("fde", "agents_mcp"), ("support_bot", "agents_mcp"), ("website", "web_mobile"), ("app_mvp", "saas_build"), ("tender_eoi", "gov_tech")):
    INSIGHT[_k] = INSIGHT[_v]
# a second line when the lead's own text names a domain
DOMAIN = [(r"\b(payments?|fintech|lending|banks?|banking|insurance|nbfc)\b", "In finance, an audit trail on every state change is what turns a regulator's question into a ten-minute answer."),
          (r"\b(health\w*|clinic\w*|patients?|medical|hospitals?)\b", "With health data, where records live and who can see them has to be settled before the first screen is designed."),
          (r"\b(marketplace|ecommerce|e-commerce|retail)\b", "In a marketplace, trust and payouts decide churn, so we build those flows first and the browsing second."),
          (r"\b(education|edtech|schools?|universit\w+)\b", "In education products, retention comes from the first-week experience, so we ship that path first."),
          (r"\b(logistics|supply chain|fleet|warehouse)\b", "In logistics, one wrong status costs more than a slow screen, so we make status the single source of truth first.")]
ACTION = {"agents_mcp": "a 1-page map of what the assistant may read and do, with permissions and a pilot scope", "data_pipeline": "a source-by-source list of where your numbers can silently break, with the checks to add",
          "automation": "a map of the 2-3 exceptions causing most rework, and which step to automate first", "saas_build": "the smallest slice that can charge money, with a 4-6 week build plan",
          "custom_software": "a short gap list: where off-the-shelf tools fail your process, and what to build first", "web_mobile": "a quick review of speed, conversion and mobile experience with the top 3 fixes",
          "product_strategy": "a sequenced roadmap draft showing what unlocks your next milestone first", "digital_transformation": "a cutover plan that keeps old and new running in parallel",
          "gov_tech": "an eligibility and registration checklist for this procurement", "white_label": "a capacity plan with named engineers reserved before award",
          "ai_media": "a pilot content workflow with a brand-consistency review step"}
for _k, _v in (("fde", "agents_mcp"), ("support_bot", "agents_mcp"), ("website", "web_mobile"), ("app_mvp", "saas_build"), ("tender_eoi", "gov_tech")):
    ACTION[_k] = ACTION[_v]
HOOK = {"agents_mcp": "an AI assistant that gets past pilot", "data_pipeline": "pipelines you can trust", "automation": "automation that survives exceptions",
        "saas_build": "from idea to a product that charges", "custom_software": "software that fits your process", "web_mobile": "a site or app that converts",
        "product_strategy": "a roadmap in the right order", "digital_transformation": "modernizing without downtime", "gov_tech": "delivery that clears procurement",
        "white_label": "delivery capacity on demand", "ai_media": "content volume without the headcount"}
for _k, _v in (("fde", "agents_mcp"), ("support_bot", "agents_mcp"), ("website", "web_mobile"), ("app_mvp", "saas_build")):
    HOOK[_k] = HOOK[_v]
# culture: one short, honest adaptation per market (greeting, closing and spelling come from reply_core.localize)
CULTURE = {"dach": "I will keep this concrete. We design for GDPR-style data handling by default.",
           "uk": "No pressure at all; a short reply either way is plenty.",
           "gulf": "It would be a pleasure to understand your priorities first.",
           "us": "Straight to the point: a short call is the fastest way to see if it fits.",
           "india": "Happy to work with your team's timeline and ways of working.",
           "nordics": "We prefer a simple, transparent plan with clear scope before anything else.",
           "netherlands": "Direct and practical: here is what we would do first.",
           "singapore": "Efficient and clear: we can start small and scale once it works."}


def link(text, url):
    return f"[[{text}|{url}]]"


def company_link():
    return link(CO, (os.environ.get("DEV_PORTFOLIO", "").strip() or SITE))


def _region(country):
    try:
        import country_profiles as cp
        return cp.profile_for(country)["region"]
    except Exception:
        return ""


def domain_line(text):
    t = (text or "").lower()
    return next((line for pat, line in DOMAIN if re.search(pat, t)), "")


def subject_for(l):
    co = (l.get("company") or "").strip()
    sig = re.sub(r"\s+", " ", (l.get("signal") or "")).strip()
    if l["pitch"] == "tender_eoi":
        return f"Expression of interest: {(sig or 'your notice')[:70]}"
    hook = HOOK.get(l["pitch"], "your project")
    return f"{co}: {hook}" if co else f"{hook[0].upper() + hook[1:]}, from Catalit AI"


def build(l, me):
    """(subject, body with [[text|url]] tokens). The caller localises the greeting/closing, then render() makes plain + HTML."""
    key = l["pitch"]
    first = (l.get("name") or "").split()[0].title() if (l.get("name") or "").split() else ""
    portfolio = company_link()
    ex = EXAMPLE.get(key, EXAMPLE["saas_build"])
    ins = INSIGHT.get(key, INSIGHT["saas_build"])
    dom = domain_line(f"{l.get('signal', '')} {l.get('company', '')}")
    culture = CULTURE.get(_region(l.get("country", "")), "")
    sign = f"{me['DEV_NAME']}\n{portfolio}" + (f"\n{me['DEV_PHONE']}" if me.get("DEV_PHONE") else "")
    optout = "If this is not relevant, reply 'no' and I will not write again."
    act = ACTION.get(key, ACTION["saas_build"])
    if key == "tender_eoi":
        title = (l.get("signal") or "your notice")[:140]
        body = (f"Hello {first or 'there'},\n\nWe noticed your published notice: \"{title}\" ({l['source'].replace('Tender portal ', '')}).\n\n"
                f"• Who we are: {portfolio}, software, web and mobile platforms, data systems and government-grade portals\n"
                f"• Proof: we have delivered similar work, for example {ex}\n"
                f"• Watch-out: {ins}{(' ' + dom) if dom else ''}\n"
                f"• Our first step: {act}\n"
                f"• Your next step: confirm whether international suppliers may bid, and share the tender documents and registration requirements\n\n"
                f"{culture}\n\nKind regards,\n{sign}\n\n{optout}")
    else:
        src = {"HN": "your Hacker News post", "Reddit": "your Reddit post", "Funding": "the recent funding news", "YC": "your Y Combinator hiring post",
               "LinkedIn": "your LinkedIn post"}
        ctx = next((v for k, v in src.items() if (l.get("source") or "").startswith(k)), "")
        what = PITCHES(key)
        opener = f"I read {ctx} about {what}." if ctx else f"I came across your work and the need around {what}."
        body = (f"Hi {first or 'there'},\n\n{opener}\n\n"
                f"• What we noticed: {ins}{(' ' + dom) if dom else ''}\n"
                f"• Proof: we have done similar projects, for example {ex}\n"
                f"• Why us: {portfolio}, a small senior team, one point of contact, a short paid discovery first, then a fixed-scope build\n"
                f"• What you get first: {act}\n"
                f"• Next step: reply 'yes' or pick a 20-minute slot this week\n\n"
                f"{culture}\n\nThanks,\n{sign}\n\n{optout}")
    return subject_for(l), re.sub(r"\n{3,}", "\n\n", re.sub(r"  +", " ", body)).replace("\n\n\nThanks", "\n\nThanks")


def PITCHES(key):
    import dev_send
    return dev_send.PITCH.get(key, dev_send.PITCH["app_mvp"])[1]


TOKEN = re.compile(r"\[\[([^|\]]+)\|([^\]]+)\]\]")


def render(body):
    """(plain text, html): [[text|url]] becomes 'text (url)' in plain and a real hyperlink in HTML."""
    plain = TOKEN.sub(lambda m: f"{m.group(1)} ({m.group(2)})" if m.group(2) not in m.group(1) else m.group(2), body)
    return plain, _html_of(body)


def _html_of(body):
    out, pos = [], 0
    for m in TOKEN.finditer(body):
        out.append(_html.escape(body[pos:m.start()]).replace("\n", "<br>"))
        out.append(f'<a href="{_html.escape(m.group(2), quote=True)}">{_html.escape(m.group(1))}</a>'); pos = m.end()
    out.append(_html.escape(body[pos:]).replace("\n", "<br>"))
    h = "".join(out)
    h = re.sub(r"((?:(?:<br>)?• .*?(?=<br>(?!• )|$))+)", lambda m: "<ul>" + "".join(f"<li>{x.strip()}</li>" for x in re.split(r"(?:<br>)?• ", m.group(1)) if x.strip()) + "</ul>", h)
    h = h.replace("</ul><br>", "</ul>").replace("<br><ul>", "<ul>")
    return '<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.5">' + h + "</div>"


def dress(msg, plain, html, sender):
    """Plain + HTML versions, and a 'Catalit AI' display name on the From line."""
    msg.set_content(plain.strip() + "\n")
    msg.add_alternative(html, subtype="html")
    del msg["From"]; msg["From"] = f"{CO} <{sender}>"
    return msg


def followup_extra(l):
    """Bullets added to every follow-up (same days and loop as before): a relevant example and one concrete next step."""
    key = l.get("pitch") or "app_mvp"
    return (f"\n\n• Relevant example: {EXAMPLE.get(key, EXAMPLE['saas_build'])}\n"
            f"• What you get first: {ACTION.get(key, ACTION['saas_build'])}\n"
            f"• Next step: reply 'yes' or pick a 20-minute slot")
