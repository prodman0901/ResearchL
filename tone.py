"""Region-appropriate email tone. detect() reads the location out of a job row / post text; the hint steers the GPT email,
and OPENINGS give the no-GPT fallback template a matching first line. Only tone changes: facts stay the same."""
import re

REGIONS = [  # (key, regex on location text)
    ("us", r"united states|\busa\b|\bu\.s\.|new york|san francisco|seattle|austin|boston|chicago|california|texas"),
    ("uk", r"united kingdom|\buk\b|england|scotland|wales|london|manchester|edinburgh|bristol|leeds"),
    ("de", r"germany|deutschland|berlin|munich|münchen|hamburg|frankfurt|cologne|stuttgart"),
    ("nl_se", r"netherlands|amsterdam|rotterdam|utrecht|eindhoven|sweden|stockholm|gothenburg|malm[oö]|denmark|copenhagen|norway|oslo|finland|helsinki"),
    ("fr", r"france|paris|lyon|toulouse|belgium|brussels|luxembourg|switzerland|zurich|geneva"),
    ("south_eu", r"poland|warsaw|krak[oó]w|wroc|spain|madrid|barcelona|portugal|lisbon|porto|italy|milan|rome"),
    ("anglo", r"ireland|dublin|canada|toronto|vancouver|montreal|australia|sydney|melbourne|new zealand|auckland"),
    ("sg", r"singapore|hong kong|malaysia|kuala lumpur"),
    ("gulf", r"united arab emirates|\buae\b|dubai|abu dhabi|saudi|riyadh|qatar|doha|bahrain|kuwait|oman"),
]
HINTS = {
    "us": "Tone: direct, confident, results-oriented. Get to the point quickly and lead with measurable impact.",
    "uk": "Tone: polite, understated, concise. Professional but not promotional; no exaggerated claims.",
    "de": "Tone: structured, factual, specific. State experience and specialization plainly; no vague claims.",
    "nl_se": "Tone: friendly, direct, collaborative. Short; emphasise ownership and teamwork; no flattery.",
    "fr": "Tone: formal and thoughtful. Formal register, establish credibility before asking for a conversation.",
    "south_eu": "Tone: warm and professional. Courteous, with one genuine observation about the company or role.",
    "anglo": "Tone: approachable and professional. Friendly greeting, genuine interest, low-pressure request.",
    "sg": "Tone: polished, concise, respectful. State relevance immediately and make a specific, modest request.",
    "gulf": "Tone: respectful and courteous. Polite greeting, relationship-oriented, clear value without being pushy.",
}
OPENINGS = {
    "us": "I came across the {role} opening at {company} and would like to apply.",
    "uk": "I came across the {role} opening at {company} and would be grateful to be considered.",
    "de": "I am writing regarding the {role} position at {company}. My experience covers roadmap ownership, experimentation and data-driven prioritisation.",
    "nl_se": "I saw the {role} opening at {company} and would love to learn more about the team and apply.",
    "fr": "I am writing to apply for the {role} position at {company}.",
    "south_eu": "I came across the {role} opening at {company} and was interested in the team's work, so I would like to apply.",
    "anglo": "Hope you're doing well. I came across the {role} opening at {company} and would love to be considered.",
    "sg": "I am interested in the {role} opening at {company} and would appreciate the opportunity to connect.",
    "gulf": "I hope this message finds you well. I am writing to express my interest in the {role} position at {company}.",
    "default": "I came across the {role} opening at {company} and would like to apply.",
}


def detect(text):
    head = (text or "")[:400]
    for key, pat in REGIONS:
        if re.search(pat, head, re.I):
            return key
    return "default"


def hint(key):
    return HINTS.get(key, "")


def opening(key, role, company):
    return OPENINGS.get(key, OPENINGS["default"]).format(role=role, company=company)
