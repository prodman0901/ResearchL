"""Country profiles: how resume wording and outreach-email tone should differ by market.

Built from docs/country_playbook.md (read that for sources and what is unverified). The resume layout is fixed to ONE page, so a
profile only steers wording, emphasis, spelling and the order of facts that already exist. It never adds a photo, date of birth,
nationality or visa claim, and never invents anything.

    profile_for("Germany")["region"]            -> "dach"
    resume_prompt_block("United Kingdom")       -> text to append to the resume rewriter's prompt
    email_prompt_block("UAE")                   -> text to append to the email writer's prompt
    apply_spelling("Monetization", "UK")        -> "Monetisation"

Yatharth is based in India and would need visa sponsorship outside India; the email notes say so truthfully and nothing more.
"""
import re

_SPONSOR = "Yatharth is based in India and would need visa sponsorship outside India; say that truthfully and briefly, never claim visa eligibility."

PROFILES = {
    "india": {
        "region": "india", "spelling": "UK",
        "resume_notes": [
            "Keep the wording plain, factual and achievement-led; one page is the norm here.",
            "Lead each bullet with the business outcome and the exact number already on the resume.",
            "Use British-leaning spelling (organise, optimisation).",
            "Do not add a photo, declaration or personal details.",
        ],
        "email_tone": [
            "Respectful and warm; slightly formal with seniors: 'Dear Ms Rao,' or 'Hello Priya,' when the first name is known.",
            "Sign off 'Regards' or 'Best regards'.",
            "Brief and efficient, 90-130 words; mention the closest relevant experience first.",
            "Do not volunteer notice period or salary expectations.",
        ],
        "followup_days": [3, 7, 14],
        "values": ["respect for seniority", "stability and loyalty", "relationships", "hard work"],
    },
    "us": {
        "region": "us", "spelling": "US",
        "resume_notes": [
            "Lead every bullet with a strong verb and the measurable result already on the resume; ownership and impact first.",
            "Quantified outcomes beat duties; keep the exact numbers unchanged.",
            "Use American spelling (organize, optimization).",
            "Keep it confident and direct, no filler adjectives.",
        ],
        "email_tone": [
            "Direct and brief, 80-120 words; first names from the start ('Hi Sam,').",
            "Open with the point and the ask; one strong proof point with a number.",
            "Sign off 'Best,' or 'Thanks,'. Confident, outcome-led self-promotion is expected.",
            "State the sponsorship need plainly and early: " + _SPONSOR,
        ],
        "followup_days": [7, 14],
        "values": ["ownership", "impact", "speed", "individual achievement"],
    },
    "canada": {
        "region": "canada", "spelling": "US",
        "resume_notes": [
            "Quantified, achievement-led bullets; keep the exact numbers unchanged.",
            "Use the -ize spellings (organize, optimization); leave -our/-re words as written (Canadian spelling is mixed).",
            "Polite and factual rather than boastful.",
            "Do not add a photo or personal details.",
        ],
        "email_tone": [
            "Friendly and polite, slightly more understated than the US; first names are fine.",
            "Sign off 'Kind regards,' or 'Best regards,'; 90-120 words.",
            "Lead with the closest relevant proof point.",
            "Mention work authorisation briefly and truthfully: " + _SPONSOR,
        ],
        "followup_days": [7, 14],
        "values": ["politeness", "fairness", "teamwork", "multiculturalism"],
    },
    "uk": {
        "region": "uk", "spelling": "UK",
        "resume_notes": [
            "Use British spelling (organise, optimisation, prioritisation, programme where it is a noun).",
            "Plain, understated wording; let the figures speak and avoid superlatives.",
            "Order facts so the most relevant experience for the role appears first within each block.",
            "Do not add a photo, date of birth or personal details.",
        ],
        "email_tone": [
            "Polite, understated and indirect: 'I would be keen to...', never a hard sell.",
            "'Dear Mr/Ms Surname,' for a stranger, 'Hi Sam,' once first names are in use; sign off 'Kind regards,'.",
            "90-130 words; one or two concrete proof points, modestly phrased.",
            "State the sponsorship need plainly and without apology: " + _SPONSOR,
        ],
        "followup_days": [7, 14],
        "values": ["modesty", "politeness", "fairness", "understatement"],
    },
    "ireland": {
        "region": "ireland", "spelling": "UK",
        "resume_notes": [
            "Use British spelling (organise, optimisation).",
            "Plain, modest, factual bullets with the exact numbers already on the resume.",
            "Keep the wording ATS-friendly: standard words, no decoration.",
            "Do not add a photo or personal details.",
        ],
        "email_tone": [
            "Friendly, polite and a little less reserved than the UK; first names are common.",
            "Sign off 'Kind regards,'; 90-120 words; modest, no hype.",
            "Lead with the most relevant proof point.",
            "Mention sponsorship plainly: " + _SPONSOR,
        ],
        "followup_days": [7, 14],
        "values": ["friendliness", "modesty", "relationships", "flexibility"],
    },
    "dach": {
        "region": "dach", "spelling": "UK",
        "resume_notes": [
            "Precise, complete and factual; emphasise qualifications, tools and scope exactly as stated on the resume.",
            "Avoid hype and superlatives; keep every number exactly as written.",
            "Use British spelling; keep wording formal and unambiguous.",
            "Never add a photo, date of birth, marital status or signature line.",
        ],
        "email_tone": [
            "Formal and precise. English: 'Dear Ms Müller,' or 'Dear Dr Schmidt,' (include academic titles); German-speaking recipient: 'Sehr geehrte Frau Müller,' with a comma.",
            "Sign off 'Kind regards,' (or 'Mit freundlichen Grüßen' if writing in German); no first names until offered.",
            "Lead with the exact role and the qualifications that match it; 100-140 words; no hype.",
            "Say 'I would need visa sponsorship' without claiming any visa eligibility: " + _SPONSOR,
        ],
        "followup_days": [10, 21],
        "values": ["precision", "reliability", "punctuality", "qualifications", "privacy"],
    },
    "netherlands": {
        "region": "netherlands", "spelling": "UK",
        "resume_notes": [
            "Concise and direct: as few words as carry the fact.",
            "Plain, honest wording; keep the numbers exactly as written; no embellishment.",
            "Use British spelling.",
            "Do not add a photo or personal details.",
        ],
        "email_tone": [
            "Direct, informal and to the point; first names quickly ('Hi Anna,'). Sign off 'Kind regards,' or 'Best,'.",
            "Short: 70-110 words; say plainly what you want and why you fit.",
            "Honest and unembellished; the directness is about the work, not the person.",
            "State the sponsorship need clearly: " + _SPONSOR,
        ],
        "followup_days": [7, 14],
        "values": ["directness", "equality", "pragmatism", "work-life balance"],
    },
    "france": {
        "region": "france", "spelling": "UK",
        "resume_notes": [
            "Structured, logical wording; state scope and results with the exact numbers already on the resume.",
            "Keep the register formal and precise; avoid casual phrasing.",
            "Use British spelling.",
            "Do not add a photo or personal details.",
        ],
        "email_tone": [
            "Formal and courteous; 'Dear Madam, Dear Sir,' if unknown, 'Dear Ms Dupont,' with a name; French 'Bonjour Madame Dupont,' and 'Cordialement' if writing in French.",
            "Structured: who you are, the role, why you fit, one proof point; 100-140 words.",
            "Polite formulae are expected; do not be abrupt.",
            "Mention sponsorship plainly: " + _SPONSOR,
        ],
        "followup_days": [7, 14],
        "values": ["education and qualifications", "logic and rigour", "formality", "privacy"],
    },
    "nordics": {
        "region": "nordics", "spelling": "UK",
        "resume_notes": [
            "Modest, factual and plain; results stated without superlatives; keep numbers exact.",
            "Emphasise team collaboration and outcomes over personal heroics where the resume supports it.",
            "Use British spelling.",
            "Do not add a photo or personal details.",
        ],
        "email_tone": [
            "Flat-hierarchy and informal: first names, 'Hi Anna,'; sign off 'Best regards,' or 'Kind regards,'.",
            "Short and task-focused, 70-110 words; do not over-praise or hard-sell.",
            "One honest proof point and a plain ask.",
            "Be honest about the sponsorship need: " + _SPONSOR,
        ],
        "followup_days": [7, 14],
        "values": ["equality", "consensus", "modesty", "work-life balance", "trust"],
    },
    "gulf": {
        "region": "gulf", "spelling": "UK",
        "resume_notes": [
            "Respectful, professional wording; emphasise stability, scale and delivery for large organisations as already stated.",
            "Keep numbers exact and claims factual; no casual phrasing.",
            "Use British spelling.",
            "Do not add photo, nationality, visa status, date of birth or ID numbers (supplied only on request).",
        ],
        "email_tone": [
            "Respectful and relationship-first: a warm one-line opening, then the purpose. 'Dear Mr Ahmed,' (title and name); no first names until invited.",
            "Sign off 'Best regards,' or 'Kind regards,'; 100-140 words; courteous, never blunt or transactional.",
            "Be patient: do not pressure on timelines; one polite follow-up is enough at first.",
            "Say you are open to relocating with employer visa sponsorship, truthfully: " + _SPONSOR,
        ],
        "followup_days": [5, 10, 21],
        "values": ["relationships and trust", "respect for seniority", "hospitality", "stability and loyalty"],
    },
    "singapore": {
        "region": "singapore", "spelling": "UK",
        "resume_notes": [
            "Concise, results-oriented wording with the exact numbers already on the resume.",
            "Emphasise efficiency, delivery and cross-functional execution as stated.",
            "Use British spelling.",
            "Do not add a photo or personal details.",
        ],
        "email_tone": [
            "Formal but efficient: 'Dear Mr Tan,' to start, move to first names only after they do; sign off 'Best regards,'.",
            "Prompt, concise, 80-120 words; results first; avoid blunt criticism or pressure.",
            "State the Employment Pass need briefly and truthfully: " + _SPONSOR,
            "Respectful of hierarchy; polite and indirect about anything uncertain.",
        ],
        "followup_days": [5, 10, 21],
        "values": ["efficiency", "results", "preparedness", "harmony", "meritocracy"],
    },
    "anz": {
        "region": "anz", "spelling": "UK",
        "resume_notes": [
            "Use Australian/British spelling (organise, optimisation).",
            "Down-to-earth, practical wording with the exact results; no hype or tall-poppy bragging.",
            "Order facts so what is most relevant to the role comes first inside each block.",
            "Do not add a photo, date of birth or nationality.",
        ],
        "email_tone": [
            "Friendly, direct and informal; first names straight away ('Hi Sam,'); sign off 'Kind regards,' or 'Cheers,' only if they do.",
            "Short, 70-110 words; practical and unpretentious, humble about wins.",
            "Mention the visa need plainly: " + _SPONSOR,
            "No hard sell; show you have done the work and can start the conversation.",
        ],
        "followup_days": [7, 14],
        "values": ["egalitarianism", "informality", "directness with humour", "practicality"],
    },
    "japan": {
        "region": "japan", "spelling": "US",
        "resume_notes": [
            "Modest, accurate and neutral wording; state facts and scope without boasting; numbers exactly as written.",
            "Prefer duties-plus-results phrasing that shows diligence and teamwork where the resume supports it.",
            "Use American spelling (international English).",
            "Never add a photo or personal details; this is not a rirekisho.",
        ],
        "email_tone": [
            "Formal, humble and indirect: 'Dear Mr Tanaka,' (surname) and a polite opening line before the purpose; sign off 'Sincerely,' or 'Best regards,'.",
            "State the purpose clearly but softly; one role-specific application, 100-140 words.",
            "Show attention to detail: no typos, accurate role title, nothing exaggerated.",
            "Mention sponsorship plainly and respectfully: " + _SPONSOR,
        ],
        "followup_days": [14, 30],
        "values": ["respect", "humility", "diligence", "harmony", "attention to detail"],
    },
}

# country (lowercase) -> region id. Anything not listed falls back to "india" (neutral default).
_COUNTRY_TO_REGION = {}
for _region, _names in {
    "india": ["india", "in", "bharat"],
    "us": ["united states", "united states of america", "usa", "us", "u.s.", "u.s.a.", "america"],
    "canada": ["canada", "ca"],
    "uk": ["united kingdom", "uk", "u.k.", "great britain", "gb", "england", "scotland", "wales", "northern ireland", "britain"],
    "ireland": ["ireland", "republic of ireland", "ie", "eire"],
    "dach": ["germany", "deutschland", "de", "austria", "switzerland", "schweiz", "suisse", "at", "ch", "liechtenstein"],
    "netherlands": ["netherlands", "the netherlands", "holland", "nl"],
    "france": ["france", "fr"],
    "nordics": ["sweden", "denmark", "norway", "finland", "iceland", "se", "dk", "no", "fi"],
    "gulf": ["uae", "united arab emirates", "emirates", "ae", "saudi arabia", "saudi", "ksa", "sa", "qatar", "kuwait", "bahrain", "oman"],
    "singapore": ["singapore", "sg"],
    "anz": ["australia", "new zealand", "au", "nz", "aotearoa"],
    "japan": ["japan", "jp"],
}.items():
    for _n in _names:
        _COUNTRY_TO_REGION[_n] = _region


def profile_for(country_name):
    """The profile for a country string; '', 'Remote', None and unknown places get the neutral India-style default."""
    key = re.sub(r"\s+", " ", (country_name or "").strip().lower())
    key = re.sub(r"^(remote\s*[-,/(]\s*|remote in\s+)", "", key).strip(" )")
    return PROFILES[_COUNTRY_TO_REGION.get(key, "india")]


def _lines(items):
    return "\n".join(f"- {x}" for x in items)


def resume_prompt_block(country):
    p = profile_for(country)
    return (f"COUNTRY CONVENTIONS for this application ({p['region'].upper()}): wording only. The page layout is fixed to one page; "
            f"never add a photo, date of birth, nationality, visa status or any fact that is not already on the resume.\n"
            f"Spelling: {'American' if p['spelling'] == 'US' else 'British'}.\n"
            f"Follow these:\n{_lines(p['resume_notes'])}\n"
            f"What this market values (emphasise it only where the resume already supports it): {', '.join(p['values'])}.")


def email_prompt_block(country):
    p = profile_for(country)
    return (f"COUNTRY TONE for this email ({p['region'].upper()}): style only; never change or add facts.\n"
            f"Spelling: {'American' if p['spelling'] == 'US' else 'British'}.\n"
            f"Follow these:\n{_lines(p['email_tone'])}\n"
            f"What this market values: {', '.join(p['values'])}.\n"
            f"Suggested follow-up gaps in days: {', '.join(str(d) for d in p['followup_days'])} (informational).")


# ---------- spelling ----------
# American words that take -ise in British spelling. The British form is derived by turning the first "iz" into "is" (and "yz" into "ys").
_ISE_WORDS = """
organize organizes organized organizing organization organizations organizational
optimize optimizes optimized optimizing optimization optimizations
prioritize prioritizes prioritized prioritizing prioritization prioritizations
personalize personalizes personalized personalizing personalization personalizations
monetize monetizes monetized monetizing monetization
customize customizes customized customizing customization customizations
standardize standardizes standardized standardizing standardization
utilize utilizes utilized utilizing utilization
localize localizes localized localizing localization
minimize minimizes minimized minimizing maximize maximizes maximized maximizing
synchronize synchronizes synchronized synchronizing synchronization
recognize recognizes recognized recognizing realize realizes realized realizing realization
summarize summarizes summarized summarizing
visualize visualizes visualized visualizing visualization visualizations
specialize specializes specialized specializing specialization
capitalize capitalizes capitalized capitalizing capitalization
centralize centralizes centralized centralizing centralization
operationalize operationalized modernize modernizes modernized modernizing modernization
digitize digitizes digitized digitizing digitization
finalize finalizes finalized finalizing normalize normalizes normalized normalizing normalization
stabilize stabilizes stabilized stabilizing mobilize mobilizes mobilized mobilizing mobilization
authorize authorizes authorized authorizing authorization authorizations
categorize categorizes categorized categorizing categorization
characterize characterizes characterized characterizing characterization
emphasize emphasizes emphasized emphasizing harmonize harmonized harmonization
commercialize commercialized commercialization formalize formalized formalization
globalize globalized globalization productize productized productization
analyze analyzes analyzed analyzing
""".split()
_OTHER = {
    "behavior": "behaviour", "behaviors": "behaviours", "behavioral": "behavioural",
    "center": "centre", "centers": "centres", "centered": "centred",
    "color": "colour", "colors": "colours", "colored": "coloured", "favor": "favour", "favorite": "favourite", "favorites": "favourites",
    "labor": "labour", "honor": "honour", "neighbor": "neighbour", "defense": "defence",
    "catalog": "catalogue", "catalogs": "catalogues", "fulfill": "fulfil", "fulfillment": "fulfilment",
    "modeling": "modelling", "modeled": "modelled", "labeling": "labelling", "labeled": "labelled",
    "signaling": "signalling", "canceling": "cancelling", "traveling": "travelling", "enrollment": "enrolment",
}


def _uk_form(w):
    return w.replace("yz", "ys", 1) if "yz" in w else w.replace("iz", "is", 1)


_US2UK = {w: _uk_form(w) for w in _ISE_WORDS}
_US2UK.update(_OTHER)
_UK2US = {uk: us for us, uk in _US2UK.items()}
_UK2US["programme"] = "program"; _UK2US["programmes"] = "programs"

# "program" is only changed in clearly non-computing phrases ("loyalty program"); never in "programming", "program manager" or "a program that ...".
_PROGRAM_CONTEXT = ("training", "loyalty", "referral", "rewards", "reward", "incentive", "graduate", "internship", "partner", "partnership",
                    "accelerator", "fellowship", "mentorship", "ambassador", "pilot", "learning", "education", "exchange", "cohort",
                    "membership", "scholarship", "apprenticeship", "outreach", "onboarding", "wellness", "research")
_WORD = re.compile(r"(?<![\w@/.])([A-Za-z]+)(?![\w@/]|\.\w)")


def _match_case(src, dst):
    if src.isupper() and len(src) > 1:
        return src                       # acronym: leave untouched
    if src[:1].isupper():
        return dst[:1].upper() + dst[1:]
    return dst


def apply_spelling(text, spelling, protect=()):
    """Convert a fixed list of common US<->UK spellings. `spelling` is 'US' or 'UK' (the target). ALL-CAPS words (acronyms), text
    inside URLs/emails/handles and any phrase listed in `protect` (proper nouns, product names) are left untouched."""
    spelling = (spelling or "").upper()
    if spelling not in ("US", "UK") or not text:
        return text
    table = _US2UK if spelling == "UK" else _UK2US
    shelter = {}
    for i, ph in enumerate(sorted(protect, key=len, reverse=True)):
        text = re.sub(re.escape(ph), lambda m, i=i: shelter.setdefault(f"\x00{i}\x00", m.group(0)) and f"\x00{i}\x00", text, flags=re.I) if ph else text
    prev = {"end": 0}

    def fix(m):
        w = m.group(1)
        if w.isupper() and len(w) > 1:
            return w
        low = w.lower()
        if spelling == "UK" and low in ("program", "programs"):
            tail = text[m.end():m.end() + 12].lower()
            head = text[max(0, m.start() - 24):m.start()].lower().split()
            if head and head[-1] in _PROGRAM_CONTEXT and not tail.lstrip().startswith(("manag", "ming", "mer")):
                return _match_case(w, low.replace("program", "programme"))
            return w
        if low in table:
            return _match_case(w, table[low])
        return w
    out = _WORD.sub(fix, text)
    for k, v in shelter.items():
        out = out.replace(k, v)
    return out
