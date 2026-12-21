"""Catalit AI outreach to dev leads: personalised, country-aware, crisp, every link a real hyperlink. Rule-based (no model).
Speaks as Catalit AI only: no job context, no personal LinkedIn. Only real, verifiable projects are named (from the Catalit site)."""
import html as _html, os, re

SITE = "https://prodman0901.github.io/catalitai"
CO = "Catalit AI"

CATALIT_FACTS = ("Catalit AI is a technology and product engineering company: AI solutions, custom software, web and mobile apps, SaaS and MVPs, product strategy and "
                 "go-to-market, digital transformation, government technology. Delivered work: Verte (website), Scan2Fit (product), an ETL tool moving data between Anaplan and Fluence; client work in web, mobile apps, ETL and custom software. Never mention anyone's job, employer or personal background.")

# real projects only (Catalit site): key -> (sentence fragment with [[text|url]] link tokens)
VERTE = "Verte"
SCAN = "Scan2Fit"
ANAFLUX = "an ETL tool that moves data between Anaplan and Fluence"
EXAMPLE = {
    "web_mobile": f"a website for {VERTE} and a mobile app for a product team in Europe",
    "data_pipeline": f"{ANAFLUX}",
    "automation": f"{ANAFLUX}, plus custom software for a business in the Middle East",
    "saas_build": f"{SCAN}, a product we took from idea to launch",
    "custom_software": f"custom software for a business in the Middle East and {SCAN}",
    "product_strategy": f"{SCAN}, a product we took from idea to launch",
    "agents_mcp": f"data-integration work ({ANAFLUX}), the groundwork AI systems depend on",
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


import hashlib


def pick(seed, options):
    """A stable choice per recipient, so no two leads get the same wording and the same lead always gets the same one."""
    return options[int(hashlib.md5((seed or "x").encode()).hexdigest(), 16) % len(options)]


WHY = ["a small senior team, one point of contact, a short paid discovery first, then a fixed-scope build",
       "senior engineers and product people working directly with you: a paid discovery sprint first, then a build with a fixed scope",
       "a compact senior team with a single point of contact; we begin with a short paid discovery and then move to a fixed-scope build"]
NEXTS = ["reply 'yes' or pick a 20-minute slot this week",
         "reply 'yes' and I will send the outline, or suggest a 20-minute slot that suits you",
         "if useful, reply 'yes' and I will share a short outline; a 20-minute call also works"]
PROOF = ["we have done similar projects, for example", "our recent work includes", "close to this, we have delivered"]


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


JOB_SRC = re.compile(r"^(HN|RemoteOK|Jobicy|Arbeitnow|Himalayas|LinkedIn|WeWorkRemotely|Remotive)", re.I)
THEMES = [  # (pattern, what the work is, what we noticed, what you get first, pitch key)
    (r"fraud|risk|aml|kyc|chargeback", "fraud and risk analytics", "Fraud models rarely fail on the algorithm; they fail on late or inconsistent data, so event timing and lineage come before any model tuning.", "a map of your fraud signals with their latency and gaps, plus the first 3 fixes", "data_pipeline"),
    (r"forward[- ]deployed|\bfde\b|solutions? engineer|solution architect", "customer-embedded engineering", "Embedded work stalls on integrations, not features: access, data quality and change management are the three blockers in almost every enterprise rollout.", "an integration-readiness checklist for your next customer rollout", "fde"),
    (r"\brag\b|retrieval|llm|genai|generative|prompt|ai engineer|machine learning|\bml\b", "LLM and RAG features", "RAG answers are only as good as retrieval: most wrong answers trace to chunking and stale documents, not the model.", "a retrieval-quality audit on your own documents with 20 test questions", "agents_mcp"),
    (r"agent", "AI agents", "Agents lose trust at the handoff, so we define when the agent acts and when it asks a human before writing any prompt.", "an agent scope: allowed actions, permissions and escalation rules", "agents_mcp"),
    (r"\bqa\b|test automation|quality assurance|sdet", "QA and test automation", "Flaky tests cost more than missing ones: once a red build is ignored, the suite is worth nothing.", "a test-suite health report: the 10 flakiest tests and a stabilisation plan", "custom_software"),
    (r"crm|lifecycle|marketing automation|hubspot|salesforce|\bcdp\b", "CRM and lifecycle automation", "Lifecycle programmes break on identity: one customer split across three profiles quietly halves every campaign metric.", "an identity and event audit, with the first automations worth building", "automation"),
    (r"etl|data pipeline|data engineer|warehouse|dbt|airflow|analytics engineer|\bbi\b|dashboard|analytics", "data pipelines and analytics", "Dashboards break upstream: one silent schema change in a source corrupts every number downstream.", "a source-by-source list of where your numbers can silently break, with the checks to add", "data_pipeline"),
    (r"mobile|android|\bios\b|react native|flutter", "a mobile app", "Mobile retention is decided in the first session, so the onboarding path matters more than the feature list.", "a first-session flow review with the 3 biggest drop-off fixes", "web_mobile"),
    (r"front-?end|web app|website|react|next\.?js|\bui\b|\bux\b", "a web product", "A web app that is slow on a mid-range phone loses people before the first click, so we budget performance on real devices.", "a quick speed and conversion review with the top 3 fixes", "web_mobile"),
    (r"integration|ipaas|\bapi\b|\berp\b|\bsap\b|workflow|automation", "systems integration and automation", "Automating a messy process only makes the mess faster; the 2-3 exceptions that cause most rework come first.", "an exceptions map showing which step to automate first", "automation"),
    (r"devops|cloud|kubernetes|\baws\b|azure|infrastructure|platform engineer|\bsre\b", "cloud and platform engineering", "Cloud bills and outages usually trace to a few unowned defaults, so we start with an ownership and cost map.", "a cloud cost and reliability review with the first 5 fixes", "digital_transformation"),
    (r"e-?procurement|e-?gp|portal|ministry|government|public sector|digital transformation|modernis|modernization", "a public-sector digital platform", "Public-sector bids are lost more often on eligibility and registration paperwork than on price.", "an eligibility and registration checklist for this procurement", "gov_tech"),
    (r"founding|saas|\bmvp\b|startup|product engineer|full[- ]?stack|software engineer|backend|developer", "product engineering", "The real MVP risk is rarely the code: it is building the whole product before one paying user exists.", "the smallest slice that can charge money, with a 4-6 week build plan", "saas_build"),
]
BAD_JOB = re.compile(r"account executive|sales|recruit|talent|human resources|financial management|\bintern\b|consultant|marketing manager|customer success|support specialist", re.I)
TENDER_OK = re.compile(r"software|platform|portal|system|digital|\bict\b|application|website|\bapp\b|develop|data|e-?gov|technology|erp|mobile|cloud|\bit\b", re.I)
TENDER_JUNK = re.compile(r"access to information|information policy|general information|useful information|documents and guidelines|keterangan|annonces d.information|hinweisgeber|weitere informationen|click there|google play|eforms|compliance and oversight|permit|recruitment of|individual consultant|specialist", re.I)


def src_is_funding(l):
    return (l.get("source") or "").startswith("Funding")


def _a(word):
    return "an" if re.match(r"(?i)[aeiou]|hr\b|sdet", (word or "").strip()) else "a"


def fix_greeting(body, country):
    """'Hi there,' / 'Dear there,' (no contact name) becomes the country's nameless greeting."""
    import reply_core
    return re.sub(r"^(?:Hi|Hello|Dear) there,", reply_core.greeting_for(country, ""), body, count=1)


def is_job(l):
    return bool(JOB_SRC.match(l.get("source") or ""))


def title_of(l):
    """The role or headline the lead is actually about (not the whole post)."""
    sig = re.sub(r"\s+", " ", (l.get("signal") or "").replace("\u00e2", "")).strip()
    co = (l.get("company") or "").strip().lower()
    parts = [x.strip() for x in re.split(r"\s\|\s", sig) if x.strip()]
    parts = [x for x in parts if x.lower() != co and not re.fullmatch(r"(?i)[\W_]*(we.?re |we are )?hiring[\W_]*", x)]
    t = (parts[0] if parts else sig)
    t = re.sub(r"^[^\w(]+", "", t)
    t = re.split(r"\. | - Job Summary|: ", t)[0] if len(t) > 90 else t
    t = re.split(r"\.\s", t)[0]
    t = re.sub(r"\s*\((m/f/d|all genders|m/w/d)\)", "", t, flags=re.I)
    t = t[:80].strip(" -|")
    if co and t.lower().rstrip(". ").startswith(co.split()[0]) and len(t) <= len(co) + 4:
        return ""                                   # the headline is only the company name: no role to quote
    return t


def theme_of(l):
    text = f"{title_of(l)} {(l.get('signal') or '')[:500]}".lower()
    title = title_of(l).lower()
    for blob in (title, text):
        for pat, need, ins, act, key in THEMES:
            if re.search(pat, blob):
                return need, ins, act, key
    return None


def fit(l):
    """False for leads that are not a real software / data / AI need (non-tech roles, portal navigation text)."""
    sig = (l.get("signal") or "")
    if l.get("pitch") == "tender_eoi":
        return bool(TENDER_OK.search(sig)) and not TENDER_JUNK.search(sig)
    if is_job(l):
        t = title_of(l)
        if BAD_JOB.search(t):
            return False
        return theme_of(l) is not None
    return True


def subject_for(l):
    co = (l.get("company") or "").strip()
    sig = re.sub(r"\s+", " ", (l.get("signal") or "")).strip()
    if l["pitch"] == "tender_eoi":
        return f"Expression of interest: {(sig or 'your notice')[:70]}"
    th = theme_of(l) if not (l.get("source") or "").startswith("YC") else None
    if is_job(l) and title_of(l):
        t = title_of(l)[:55]
        seed = (l.get("email") or co or t)[:60]
        return pick(seed + "s", [f"{co}: your {t} role, delivered as a project", f"{t} at {co}: a fixed-scope alternative", f"Covering the {t} scope at {co} while you hire"]) if co \
            else pick(seed + "s", [f"Your {t} role, delivered as a project", f"{t}: a fixed-scope alternative"])
    if (l.get("source") or "").startswith("YC"):
        return f"{co}: a fixed-scope project while you hire" if co else "A fixed-scope project while you hire"
    if src_is_funding(l):
        return f"{co}: turning the new funding into shipped product" if co else "Turning the new funding into shipped product"
    if th:
        return f"{co}: {th[0]}, scoped in a week" if co else f"{th[0].capitalize()}, scoped in a week"
    hook = HOOK.get(l["pitch"], "your project")
    return f"{co}: {hook}" if co else f"{hook[0].upper() + hook[1:]}, from Catalit AI"


def build(l, me):
    """(subject, body with [[text|url]] tokens): centred on the lead's own requirement. Only the Catalit link is ever a link."""
    key = l["pitch"]
    first = (l.get("name") or "").split()[0].title() if (l.get("name") or "").split() else ""
    portfolio = company_link()
    th = theme_of(l) if not (l.get("source") or "").startswith("YC") else None
    need, ins, act = (th[0], th[1], th[2]) if th else (PITCHES(key), INSIGHT.get(key, INSIGHT["saas_build"]), ACTION.get(key, ACTION["saas_build"]))
    ekey = th[3] if th else key
    ex = EXAMPLE.get(ekey, EXAMPLE["saas_build"])
    dom = domain_line(f"{l.get('signal', '')} {l.get('company', '')}")
    culture = CULTURE.get(_region(l.get("country", "")), "")
    co = (l.get("company") or "").strip()
    sign = f"{me['DEV_NAME']}\n{portfolio}" + (f"\n{me['DEV_PHONE']}" if me.get("DEV_PHONE") else "")
    optout = "If this is not relevant, reply 'no' and I will not write again."
    title = title_of(l)
    if key == "tender_eoi":
        body = (f"Hello {first or 'there'},\n\nWe noticed your published notice: \"{(l.get('signal') or 'your notice')[:140]}\" ({l['source'].replace('Tender portal ', '')}).\n\n"
                f"• Who we are: {portfolio}, software, web and mobile platforms, data systems and government-grade portals\n"
                f"• Proof: we have delivered similar work, for example {ex}\n"
                f"• Watch-out: {ins}{(' ' + dom) if dom else ''}\n"
                f"• Our first step: {act}\n"
                f"• Your next step: confirm whether international suppliers may bid, and share the tender documents and registration requirements\n\n"
                f"{culture}\n\nKind regards,\n{sign}\n\n{optout}")
        return subject_for(l), re.sub(r"\n{3,}", "\n\n", body)
    src = l.get("source") or ""
    seed = (l.get("email") or l.get("company") or l.get("signal") or "")[:60]
    detail = ""
    if not is_job(l) and not src.startswith("Funding"):                 # a short quote from their own words makes the note clearly written for them
        sentence = re.split(r"(?<=[.!?])\s", re.sub(r"\s+", " ", (l.get("signal") or "")).strip())[0]
        if 35 <= len(sentence) <= 160 and not re.search(r"https?://|@", sentence):
            detail = sentence[:110].rstrip(" ,;:-")
    if is_job(l) and title:
        opener = (f"I saw {co or 'your team'} is hiring {_a(title)} {title}. That is {need} work, and a full hire takes months while this scope can start next week as a fixed project.")
        nxt = pick(seed + "n", [f"reply 'yes' and I will send a one-page outline for the {title[:50]} scope", f"reply 'yes' and a one-page outline for the {title[:50]} scope is yours", f"a 'yes' is enough: I will send a one-page outline for the {title[:50]} scope"])
    elif src.startswith("YC"):
        opener = f"I saw {co or 'your company'} is hiring on the Y Combinator jobs board. If {need} is on the roadmap, a fixed-scope project can start next week while the hiring runs."
        nxt = pick(seed + "n", ["reply 'yes' and I will send a one-page outline", "reply 'yes' and I will send a short outline of how we would start"])
    elif src.startswith("Funding"):
        opener = f"Congratulations on the news: {title or (co + ' funding')}. New capital usually means shipping faster{(', and ' + need + ' is where we help') if th else ''}."
        nxt = pick(seed + "n", NEXTS)
    else:
        opener = (f"I read this from you: \u201c{detail}\u201d. It points to {need}{(' at ' + co) if co else ''}." if detail
                  else pick(seed + "o", [f"I read your note about {need}{(' at ' + co) if co else ''}.", f"Your note about {need}{(' at ' + co) if co else ''} caught my eye.", f"I came across your post on {need}{(' at ' + co) if co else ''}."]))
        nxt = pick(seed + "n", NEXTS)
    body = (f"Hi {first or 'there'},\n\n{opener}\n\n"
            f"• What we noticed: {ins}{(' ' + dom) if dom else ''}\n"
            f"• Proof: {pick(seed + 'p', PROOF)} {ex}\n"
            f"• Why us: {portfolio}, {pick(seed + 'w', WHY)}\n"
            f"• What you get first: {act}\n"
            f"• Next step: {nxt}\n\n"
            f"{culture}\n\nThanks,\n{sign}\n\n{optout}")
    return subject_for(l), re.sub(r"\n{3,}", "\n\n", re.sub(r"  +", " ", body))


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
    msg["List-Unsubscribe"] = f"<mailto:{sender}?subject=unsubscribe>"          # lets Gmail show a normal unsubscribe option instead of a spam report; a reply 'unsubscribe' is an opt-out
    return msg


def followup_extra(l):
    """Bullets added to every follow-up (same days and loop as before): a relevant example and one concrete next step."""
    key = l.get("pitch") or "app_mvp"
    return (f"\n\n• Relevant example: {EXAMPLE.get(key, EXAMPLE['saas_build'])}\n"
            f"• What you get first: {ACTION.get(key, ACTION['saas_build'])}\n"
            f"• Next step: reply 'yes' or pick a 20-minute slot")


def send_rank(source, pitch=""):
    """Order in which NEW dev emails use the day's quota: 0 tenders, 1 community posts, 2 funding news, 3 stale jobs, 4 hiring posts, 5 everything else."""
    src = source or ""
    if pitch == "tender_eoi" or src.startswith(("Tender portal", "TED tender", "UK tender", "World Bank tender", "UK grant", "Award winner")):
        return 0
    if src.startswith(("Reddit", "Show HN", "LinkedIn post", "X post")):
        return 1
    if src.startswith("Funding"):
        return 2
    if src.startswith("Stale job"):
        return 3
    if src.startswith(("HN", "YC hiring", "Remotive", "RemoteOK", "Himalayas", "Jobicy", "Arbeitnow", "Wellfound", "Hirist")):
        return 4
    return 5


WARMUP = [5, 8, 12, 16, 20, 25, 30, 35, 40]


def warm_cap(today_ist, start="2026-12-22", full=40):
    """Daily dev-email cap for the Catalit mailbox while it warms up after Gmail's suspicious-activity flag: 5, 8, 12, 16, 20, 25, 30, 35, then 40."""
    from datetime import date
    try:
        d = (date.fromisoformat(today_ist) - date.fromisoformat(start)).days
    except Exception:
        d = 99
    return 0 if d < 0 else min(full, WARMUP[d] if d < len(WARMUP) else full)
