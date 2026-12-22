"""One list of Indian cities for every filter, query and tag. Tier 1 = the big hiring cities (searched most), tier 2 = every other city / state capital worth a post."""
import re

# display name -> aliases (lower case). Tier 1 first.
TIER1 = {
    "Bengaluru": "bengaluru|bangalore|bengalore|blr", "Mumbai": "mumbai|bombay|navi mumbai|thane", "Delhi": "delhi|new delhi|delhi ncr|ncr", "Gurugram": "gurugram|gurgaon",
    "Noida": "noida|greater noida", "Hyderabad": "hyderabad|secunderabad", "Pune": "pune|pimpri|chinchwad", "Chennai": "chennai|madras", "Kolkata": "kolkata|calcutta|howrah",
    "Ahmedabad": "ahmedabad", "Jaipur": "jaipur", "Kochi": "kochi|cochin|ernakulam", "Chandigarh": "chandigarh|mohali|panchkula", "Indore": "indore",
}
TIER2 = {
    "Ghaziabad": "ghaziabad", "Faridabad": "faridabad", "Lucknow": "lucknow", "Kanpur": "kanpur", "Nagpur": "nagpur", "Bhopal": "bhopal", "Visakhapatnam": "visakhapatnam|vizag",
    "Patna": "patna", "Vadodara": "vadodara|baroda", "Surat": "surat", "Coimbatore": "coimbatore", "Thiruvananthapuram": "thiruvananthapuram|trivandrum", "Bhubaneswar": "bhubaneswar",
    "Mysuru": "mysuru|mysore", "Mangaluru": "mangaluru|mangalore", "Nashik": "nashik", "Rajkot": "rajkot", "Ludhiana": "ludhiana", "Amritsar": "amritsar", "Jalandhar": "jalandhar",
    "Agra": "agra", "Varanasi": "varanasi|banaras", "Prayagraj": "prayagraj|allahabad", "Meerut": "meerut", "Dehradun": "dehradun", "Haridwar": "haridwar", "Jammu": "jammu",
    "Srinagar": "srinagar", "Shimla": "shimla", "Guwahati": "guwahati", "Shillong": "shillong", "Imphal": "imphal", "Ranchi": "ranchi", "Jamshedpur": "jamshedpur", "Raipur": "raipur",
    "Bhilai": "bhilai", "Jabalpur": "jabalpur", "Gwalior": "gwalior", "Jodhpur": "jodhpur", "Udaipur": "udaipur", "Kota": "kota rajasthan|kota,? rajasthan", "Ajmer": "ajmer",
    "Vijayawada": "vijayawada", "Guntur": "guntur", "Tirupati": "tirupati", "Warangal": "warangal", "Madurai": "madurai", "Tiruchirappalli": "tiruchirappalli|trichy|tiruchi",
    "Tiruppur": "tiruppur", "Hosur": "hosur", "Kozhikode": "kozhikode|calicut", "Thrissur": "thrissur", "Hubballi": "hubballi|hubli|dharwad", "Belagavi": "belagavi|belgaum",
    "Aurangabad": "aurangabad|chhatrapati sambhajinagar", "Solapur": "solapur", "Kolhapur": "kolhapur", "Cuttack": "cuttack", "Rourkela": "rourkela", "Siliguri": "siliguri",
    "Durgapur": "durgapur", "Gandhinagar": "gandhinagar", "Bhavnagar": "bhavnagar", "Panaji": "panaji|panjim|goa", "Puducherry": "puducherry|pondicherry",
    "Gorakhpur": "gorakhpur", "Bareilly": "bareilly", "Moradabad": "moradabad", "Aligarh": "aligarh", "Rohtak": "rohtak", "Sonipat": "sonipat", "Panipat": "panipat", "Karnal": "karnal",
    "Bikaner": "bikaner", "Dhanbad": "dhanbad", "Amravati": "amravati", "Nellore": "nellore", "Salem": "salem tamil nadu|salem,? tamil nadu", "Vellore": "vellore",
}
ALL = {**TIER1, **TIER2}
_ALIASES = sorted({a for v in ALL.values() for a in v.split("|")} | {"india", "pan[- ]india", "bharat"}, key=len, reverse=True)
INDIA_RE = re.compile(r"\b(?:" + "|".join(_ALIASES) + r")(?:jobs?)?\b", re.I)           # a named Indian place (or India itself); 'remote' alone does not count


def tag(city):
    """'#bangalorejobs' style hashtag for a city's display name or alias."""
    return "#" + re.sub(r"[^a-z]", "", city.lower()) + "jobs"


def tags(tier1_only=False):
    out = []
    for name, al in (TIER1 if tier1_only else ALL).items():
        out += [tag(a) for a in al.split("|") if re.fullmatch(r"[a-z ]+", a) and a not in ("ncr", "blr", "goa") and len(a) > 3][:2]
    return list(dict.fromkeys(out + ["#indiajobs", "#jobsinindia", "#hiringinindia"]))


FOREIGN_RE = re.compile(r"\b(united states|usa|u\.s\.|new york|san francisco|seattle|austin|boston|london|united kingdom|\buk\b|germany|berlin|france|paris|netherlands|amsterdam|dubai|uae|abu dhabi|saudi|singapore|canada|toronto|vancouver|australia|sydney|melbourne|ireland|dublin|spain|portugal|poland|brazil|mexico|japan|tokyo|hong kong|philippines|nigeria|south africa|europe|emea|apac|latam)\b", re.I)


# Indian-context wording that proves a post is about India even when no city is named
INDIA_SIGNAL_RE = re.compile(r"\bindia\b|\bLPA\b|\bCTC\b|\blakhs?\b|\u20b9|\bINR\b|notice period|immediate joiners?|\+91|\bIST\b|\.in\b|\bPAN India\b", re.I)


def india_evidence(text):
    """True when the text names an Indian place or carries Indian-context wording (LPA, CTC, lakhs, rupees, notice period, +91 ...)."""
    t = text or ""
    return bool(INDIA_RE.search(t) or INDIA_SIGNAL_RE.search(t))
