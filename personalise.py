"""First emails without a model: the email is assembled from the applicant's own verified facts, chosen by what THE POST asks for.
Theme detection (payments, monetisation, growth, AI, voice AI, experimentation, SaaS/B2B, platform/API, retention, consumer launch),
the role, the company, the city and the recipient's country style all come from the post text; no number appears that is not on the resume."""
import re

# (theme, regex on the post, hook phrase for the opening, resume fact: every number here is on the resume)
THEMES = [
    ("payments", r"payment|fintech|checkout|billing|wallet|upi|lending|banking|card", "payments and money movement",
     "Built Lokal's in-house payment orchestration product, used by multiple Lokal apps, and integrated payment gateways ahead of a launch in 100+ countries."),
    ("monetisation", r"monetiz|monetis|pricing|subscription|arpu|revenue|p&l|profit", "monetisation and revenue ownership",
     "Owned the P&L of a 0-to-1 marketplace: revenue up about 20x in 12 months to Rs 5.4 Cr/month, with dynamic pricing (+10% margin) and LTV-cohort offers (+33% ARPU)."),
    ("growth", r"growth|acquisition|funnel|conversion|activation|engagement|retention", "growth and funnel ownership",
     "Owned the full funnel from onboarding to paid: revenue per user up 6x, D30+ revenue from Rs 1.09 Cr to Rs 2.0 Cr/month, and 60+ releases in 18 months."),
    ("ai", r"\bai\b|machine learning|\bllm\b|genai|generative|\bml\b|rag\b|agent", "AI products",
     "Shipped LLM and RAG products end to end: an AI conversion bot, an AI supply-side bot, AI summaries (+20% talktime per consult) and voice notes (+20% talktime per booking)."),
    ("voice", r"voice|conversational|speech|call", "voice and conversational AI",
     "Built sales and service voice agents with sentiment analysis, and a BFSI voice agent designed for 1.5L+ loans a day with pilots across APAC and EMEA."),
    ("experimentation", r"a/b|experiment|data.?driven|analytics|metrics|sql|cohort", "experimentation and data-led decisions",
     "Ran 23+ A/B tests (22 positive) alongside cohort analysis across the funnel."),
    ("saas", r"saas|b2b|enterprise|dealer|inventory|api\b|integration|partner", "B2B SaaS and integrations",
     "Scaled an AI imaging SaaS from $3M to $5M+ ARR, launched inventory management for 300+ US dealers, and grew API adoption 25% while cutting integration time 40%."),
    ("platform", r"platform|marketplace|two.?sided|supply|demand", "marketplace and platform work",
     "Balanced supply and demand on a marketplace: queue management (about 13% of talktime and bookings), instant retry (+5% connectivity) and a CPM-ranked feed."),
    ("zero_to_one", r"0.?to.?1|zero.?to.?one|mvp|launch|early.?stage|startup|founding", "taking products from zero to one",
     "Took a product from MVP to launch (including Shark Tank) owning PRDs, roadmap and execution; free-to-paid conversion +15%."),
]
CITY = re.compile(r"bengaluru|bangalore|mumbai|delhi|gurugram|gurgaon|noida|hyderabad|pune|chennai|kolkata|ahmedabad|remote|london|singapore|dubai|berlin|new york|san francisco", re.I)


def themes_for(text, k=3):
    t = (text or "").lower()
    scored = sorted(((len(re.findall(rx, t)), -i, name) for i, (name, rx, _h, _f) in enumerate(THEMES)), reverse=True)
    picks = [n for c, _, n in scored if c > 0][:k]
    for n in ("monetisation", "growth", "ai"):
        if len(picks) < k and n not in picks:
            picks.append(n)
    return picks


def build(first, post_text, prof, role, company, country=""):
    """(subject, body) without a model."""
    import reply_core
    role = re.sub(r"^(we.?re hiring|hiring|job|jobs|opening|vacancy|now hiring|apply)\b[\s:|\-]*", "", role or "", flags=re.I).strip(" :-|") or "Product Manager"
    ths = themes_for(post_text, 3)
    meta = {n: (h, f) for n, _r, h, f in THEMES}
    comp = (company or "").strip()
    city = (CITY.search(post_text or "") or [None])[0]
    where = f" in {city.title()}" if city and city.lower() != "remote" else (" (remote)" if city else "")
    hook = meta[ths[0]][0]
    opening = (f"I came across the {role} opening{' at ' + comp if comp else ''}{where}. "
               f"The focus on {hook} is exactly where I have spent the last few years, so I am applying.")
    bullets = [meta[n][1] for n in ths[:3]]
    head = f"Why I'm a strong fit for the {role} role:"
    body = (f"{reply_core.greeting_for(country, first)}\n\n{opening}\n\n{head}\n" + "\n".join(f"\u2022 {b}" for b in bullets)
            + "\n\nMy resume is attached and tailored to this role. Happy to talk whenever suits you."
            + "\n\nIf this isn't the right fit, just reply and I won't follow up."
            + f"\n\n{reply_core.closing_for(country)}\n{prof['my_name']}\n{prof['my_phone']}\n{prof['my_linkedin']}")
    return f"Application: {role} | {prof['my_name']}", reply_core.spell(body, country)
