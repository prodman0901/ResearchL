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
    "agents_mcp": f"{ANAFLUX}, the data groundwork AI systems depend on",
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


SHORT = {"agents_mcp": "AI assistant", "ai_agents": "AI agent", "fde": "customer-embedded engineering", "support_bot": "support bot", "data_pipeline": "data pipeline", "automation": "workflow automation",
         "saas_build": "product build", "app_mvp": "MVP", "custom_software": "custom software", "web_mobile": "web and mobile", "website": "website", "product_strategy": "product strategy",
         "digital_transformation": "modernisation", "gov_tech": "public-sector platform", "white_label": "delivery", "ai_media": "AI content"}


def _lc(sentence):
    """Start a sentence mid-line: lower-case the first letter unless it begins an acronym."""
    s = (sentence or "").strip()
    return s if len(s) > 1 and s[1].isupper() else (s[:1].lower() + s[1:] if s else s)


def subject_for(l):
    """Short, plain subject lines, the way a person writes them (no marketing phrasing)."""
    co = (l.get("company") or "").strip()
    sig = re.sub(r"\s+", " ", (l.get("signal") or "")).strip()
    if l["pitch"] == "tender_eoi":
        return f"Expression of interest: {(sig or 'your notice')[:70]}"
    th = theme_of(l) if not (l.get("source") or "").startswith("YC") else None
    seed = (l.get("email") or co or sig)[:60]
    if is_job(l) and title_of(l):
        t = title_of(l)[:55]
        return pick(seed + "s", [f"{t} at {co}", f"{co}: your {t} role", f"Re: the {t} opening at {co}"]) if co else pick(seed + "s", [f"Your {t} role", f"About the {t} opening"])
    if (l.get("source") or "").startswith("YC"):
        return pick(seed + "s", [f"{co} on the YC jobs board", f"{co}: while you hire"]) if co else "While you hire"
    if src_is_funding(l):
        return pick(seed + "s", [f"Congrats, {co}", f"{co}'s funding news"]) if co else "About your funding news"
    if th:
        return pick(seed + "s", [f"{co}: {th[0]}", f"Quick question on {th[0]}"]) if co else f"Quick question on {th[0]}"
    hook = HOOK.get(l["pitch"], "your project")
    return f"{co}: {hook}" if co else f"{hook[0].upper() + hook[1:]}"


def build(l, me):
    """(subject, body with [[text|url]] tokens). Short plain-text note, written like a person: it starts from the lead's own words, adds one specific observation and one real example,
    and asks one easy question. Wording varies per recipient (stable choice) so no two notes read alike. Only the Catalit link is ever a link."""
    key = l["pitch"]
    first = (l.get("name") or "").split()[0].title() if (l.get("name") or "").split() else ""
    portfolio = company_link()
    th = theme_of(l) if not (l.get("source") or "").startswith("YC") else None
    need, ins, act = (th[0], th[1], th[2]) if th else (SHORT.get(key, "software"), INSIGHT.get(key, INSIGHT["saas_build"]), ACTION.get(key, ACTION["saas_build"]))
    need = re.sub(r"^(?:an?|the)\s+", "", need)                      # a noun phrase that reads naturally before 'work'
    ekey = th[3] if th else key
    ex = EXAMPLE.get(ekey, EXAMPLE["saas_build"])
    dom = domain_line(f"{l.get('signal', '')} {l.get('company', '')}")
    culture = CULTURE.get(_region(l.get("country", "")), "")
    co = (l.get("company") or "").strip()
    sign = f"{me['DEV_NAME']}\n{portfolio}" + (f"\n{me['DEV_PHONE']}" if me.get("DEV_PHONE") else "")
    optout = pick((l.get("email") or co) + "o", ["If this isn't relevant, just reply 'no' and I won't write again.", "Not the right person or not a priority? Reply 'no' and I'll leave it there.", "If it's not for you, a quick 'no' is fine and I won't follow up."])
    title = title_of(l)
    src = l.get("source") or ""
    seed = (l.get("email") or co or l.get("signal") or "")[:60]
    if key == "tender_eoi":
        portal = src.replace("Tender portal ", "")
        body = (f"Hello {first or 'there'},\n\n"
                f"I'm writing about your notice \u201c{(l.get('signal') or 'your notice')[:140]}\u201d ({portal}). {CO} builds software, web and mobile platforms and data systems; for reference, we have done {ex}.\n\n"
                f"{ins}{(' ' + dom) if dom else ''}\n\n"
                f"Could you confirm whether international suppliers may bid, and where I can find the tender documents and registration requirements?\n\n"
                f"{culture + chr(10) + chr(10) if culture else ''}Kind regards,\n{sign}\n\n{optout}")
        return subject_for(l), re.sub(r"\n{3,}", "\n\n", body)
    detail = ""
    if not is_job(l) and not src.startswith("Funding"):                 # a short quote from their own words shows the note is for them
        sentence = re.split(r"(?<=[.!?])\s", re.sub(r"\s+", " ", (l.get("signal") or "")).strip())[0]
        if 35 <= len(sentence) <= 160 and not re.search(r"https?://|@", sentence):
            detail = sentence[:110].rstrip(" ,;:-")
    at = f" at {co}" if co else ""
    if is_job(l) and title:
        opener = pick(seed + "a", [f"I saw {co or 'your team'} is hiring {_a(title)} {title}.", f"I noticed the {title} opening{at}.", f"{co or 'Your team'} has {_a(title)} {title} role open, so {need} work is probably on the plate right now."])
        link_up = pick(seed + "b", [f"A hire like that usually takes a few months to land. We could take the {need} work as a fixed-scope project and start next week, and you can keep hiring alongside it.",
                                    f"Until that seat is filled, we could pick up the {need} scope as a fixed project, starting next week.",
                                    f"If the {need} work can't wait for the hire, we can take it on as a fixed-scope project and start next week."])
    elif src.startswith("YC"):
        opener = pick(seed + "a", [f"I saw {co or 'your company'} on the Y Combinator jobs board.", f"{co or 'Your company'} is hiring on the YC jobs board, so I thought I'd write."])
        link_up = f"If {need} work is on the roadmap, a fixed-scope project can start next week while the hiring runs."
    elif src.startswith("Funding"):
        opener = pick(seed + "a", [f"Congratulations on the news: {title or (co + ' funding')}.", f"Saw the news about {co or 'your funding'}, congratulations."])
        link_up = f"New funding usually means shipping faster{(', and ' + need + ' work is where we can help') if th else ''}."
    elif detail:
        opener = pick(seed + "a", [f"You wrote: \u201c{detail}\u201d.", f"I read your note: \u201c{detail}\u201d.", f"Your post said \u201c{detail}\u201d."])
        link_up = f"That reads like {need} work{at}, which is what we do."
    else:
        opener = pick(seed + "a", [f"I read your note about {need}{at}.", f"I saw your post about {need}{at}."])
        link_up = pick(seed + "b", ["That is the kind of work we take on.", "It is the kind of project we usually run."])
    lead_in = pick(seed + "c", ["", "From past projects: ", "One thing that usually bites here: "])
    obs = (lead_in + _lc(ins)) if lead_in else ins
    proof = pick(seed + "p", [f"For reference, we have done {ex}.", f"Close to this, we have delivered {ex}.", f"Recent work of ours includes {ex}."])
    ask = pick(seed + "n", [f"If it's useful, I can send {act}. Just reply 'yes'.",
                            f"Would it help if I sent {act}? A one-word 'yes' is enough.",
                            f"Happy to start by sending {act}, or we could talk for 20 minutes this week. Whichever suits you."])
    body = (f"Hi {first or 'there'},\n\n{opener} {link_up}\n\n{obs} {proof}\n\n{ask}\n\n"
            f"{culture + chr(10) + chr(10) if culture else ''}Thanks,\n{sign}\n\n{optout}")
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
    """Follow-ups are short plain notes now: nothing is appended."""
    return ""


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
