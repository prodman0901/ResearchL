"""City and country for a sheet row.

Job rows carry 'title | company | location' on their first line; LinkedIn posts mention the place somewhere in the
opening. locate() turns either into (city, country), blank when the place is not stated. 'Remote' is the city for a
remote role with no city named. No API calls: a fixed list of cities and countries.

  python geo.py --sheet     fill city / country for rows that have none yet
"""
import argparse, os, re

# city -> (display name, country)
IN = "India"
CITIES = {}
for c, names in {
    "Bengaluru": "bengaluru|bangalore|bengalore|blr", "Mumbai": "mumbai|navi mumbai|thane|bombay", "Delhi": "delhi|new delhi",
    "Gurugram": "gurugram|gurgaon", "Noida": "noida|greater noida", "Ghaziabad": "ghaziabad", "Faridabad": "faridabad",
    "Hyderabad": "hyderabad|secunderabad", "Pune": "pune", "Chennai": "chennai|madras", "Kolkata": "kolkata|calcutta",
    "Ahmedabad": "ahmedabad", "Jaipur": "jaipur", "Kochi": "kochi|cochin|ernakulam", "Thiruvananthapuram": "thiruvananthapuram|trivandrum",
    "Chandigarh": "chandigarh|mohali|panchkula", "Indore": "indore", "Nagpur": "nagpur", "Coimbatore": "coimbatore", "Lucknow": "lucknow",
    "Bhubaneswar": "bhubaneswar", "Vadodara": "vadodara|baroda", "Surat": "surat", "Visakhapatnam": "visakhapatnam|vizag",
    "Mysuru": "mysuru|mysore", "Goa": "panaji|goa", "Bhopal": "bhopal", "Patna": "patna", "Nashik": "nashik", "Kanpur": "kanpur",
}.items():
    for n in names.split("|"):
        CITIES[n] = (c, IN)
import india as _india
for _c, _al in _india.ALL.items():
    for _n in _al.split("|"):
        if re.fullmatch(r"[a-z ]+", _n): CITIES.setdefault(_n, (_c, IN))
for country, names in {
    "United Kingdom": "london|manchester|birmingham|edinburgh|glasgow|bristol|leeds|cambridge|oxford",
    "Ireland": "dublin|cork|galway", "Germany": "berlin|munich|hamburg|frankfurt|cologne|stuttgart|dusseldorf|leipzig",
    "Netherlands": "amsterdam|rotterdam|the hague|utrecht|eindhoven", "France": "paris|lyon|toulouse|nice",
    "Spain": "madrid|barcelona|valencia", "Italy": "milan|rome|turin", "Portugal": "lisbon|porto", "Belgium": "brussels|antwerp",
    "Switzerland": "zurich|geneva|basel|lausanne|zug", "Austria": "vienna|graz", "Sweden": "stockholm|gothenburg|malmo",
    "Denmark": "copenhagen|aarhus", "Finland": "helsinki|espoo|tampere", "Norway": "oslo|bergen", "Estonia": "tallinn|tartu",
    "Poland": "warsaw|krakow|wroclaw|gdansk", "Czechia": "prague|brno", "Luxembourg": "luxembourg",
    "United States": "new york|nyc|san francisco|san jose|mountain view|palo alto|seattle|austin|boston|chicago|los angeles|san diego|"
                      "washington|atlanta|denver|dallas|houston|miami|portland|menlo park|sunnyvale|redmond|cupertino",
    "Canada": "toronto|vancouver|montreal|ottawa|calgary|waterloo", "Australia": "sydney|melbourne|brisbane|perth|canberra",
    "New Zealand": "auckland|wellington", "Singapore": "singapore", "Japan": "tokyo|osaka", "Hong Kong": "hong kong",
    "United Arab Emirates": "dubai|abu dhabi|sharjah", "Saudi Arabia": "riyadh|jeddah|dammam", "Qatar": "doha", "Kuwait": "kuwait city",
    "Bahrain": "manama", "Oman": "muscat", "Egypt": "cairo", "Israel": "tel aviv|jerusalem", "Malaysia": "kuala lumpur",
    "Indonesia": "jakarta", "Philippines": "manila", "Thailand": "bangkok", "Vietnam": "ho chi minh|hanoi", "South Africa": "johannesburg|cape town",
    "Nigeria": "lagos", "Kenya": "nairobi", "Brazil": "sao paulo", "Mexico": "mexico city", "Sri Lanka": "colombo", "Bangladesh": "dhaka",
}.items():
    for n in names.split("|"):
        CITIES[n] = (n.title() if n != "nyc" else "New York", country)
CITIES["singapore"] = ("Singapore", "Singapore"); CITIES["hong kong"] = ("Hong Kong", "Hong Kong")
CITIES["luxembourg"] = ("Luxembourg", "Luxembourg")

COUNTRIES = {"india": "India", "united kingdom": "United Kingdom", "uk": "United Kingdom", "u.k.": "United Kingdom", "england": "United Kingdom",
             "great britain": "United Kingdom", "united states": "United States", "usa": "United States", "us": "United States",
             "u.s.": "United States", "u.s.a.": "United States", "united arab emirates": "United Arab Emirates", "uae": "United Arab Emirates",
             "saudi arabia": "Saudi Arabia", "ksa": "Saudi Arabia", "germany": "Germany", "netherlands": "Netherlands", "ireland": "Ireland",
             "france": "France", "spain": "Spain", "italy": "Italy", "portugal": "Portugal", "belgium": "Belgium", "switzerland": "Switzerland",
             "austria": "Austria", "sweden": "Sweden", "denmark": "Denmark", "finland": "Finland", "norway": "Norway", "estonia": "Estonia",
             "poland": "Poland", "czechia": "Czechia", "czech republic": "Czechia", "luxembourg": "Luxembourg", "canada": "Canada",
             "australia": "Australia", "new zealand": "New Zealand", "singapore": "Singapore", "japan": "Japan", "hong kong": "Hong Kong",
             "qatar": "Qatar", "kuwait": "Kuwait", "bahrain": "Bahrain", "oman": "Oman", "egypt": "Egypt", "israel": "Israel",
             "malaysia": "Malaysia", "indonesia": "Indonesia", "philippines": "Philippines", "thailand": "Thailand", "vietnam": "Vietnam",
             "south africa": "South Africa", "nigeria": "Nigeria", "kenya": "Kenya", "brazil": "Brazil", "mexico": "Mexico",
             "sri lanka": "Sri Lanka", "bangladesh": "Bangladesh"}
ISO = {"in": "India", "us": "United States", "gb": "United Kingdom", "ae": "United Arab Emirates", "sg": "Singapore", "de": "Germany",
       "nl": "Netherlands", "ie": "Ireland", "ca": "Canada", "au": "Australia", "fr": "France", "sa": "Saudi Arabia", "qa": "Qatar"}
INDIA_STATES = re.compile(r"karnataka|maharashtra|tamil nadu|telangana|gujarat|rajasthan|kerala|west bengal|uttar pradesh|haryana|"
                          r"punjab|madhya pradesh|odisha|andhra pradesh|bihar|\bNCR\b", re.I)
INDIA_SOURCES = {"Naukri", "iimjobs", "Instahyre", "Shine"}


def _compile(table):
    return re.compile(r"(?<![a-z])(" + "|".join(sorted((re.escape(k) for k in table), key=len, reverse=True)) + r")(?![a-z])", re.I)


_CITY_RE, _COUNTRY_RE = _compile(CITIES), _compile(COUNTRIES)


def _from_place(place):
    """(city, country) from a short place string such as 'Bengaluru, Karnataka, India' or 'Remote - US'."""
    low = place.lower()
    city = country = ""
    m = _CITY_RE.search(low)
    if m:
        city, country = CITIES[m.group(1).lower()]
    cm = _COUNTRY_RE.search(re.sub(r"\bremote\b", " ", low))
    explicit = ""
    for m in _COUNTRY_RE.finditer(re.sub(r"\bremote\b", " ", low)):
        explicit = COUNTRIES[m.group(1).lower()]          # the last country named wins ('Pune, India')
    if explicit and (not country or country == explicit or not city):
        country = explicit
    if not country:
        last = re.split(r"[,|/]", place.strip())[-1].strip().lower()
        if last in ISO and len(last) == 2:
            country = ISO[last]
        elif INDIA_STATES.search(place):
            country = IN
    if re.search(r"\bremote\b|work from home|\bwfh\b|anywhere", low) and not city:
        city = "Remote"
    return city, country


def locate(text, source=""):
    """(city, country) for a sheet row's text."""
    first = (text or "").split("\n")[0]
    if source != "LinkedIn post" and first.count("|") >= 2:
        city, country = _from_place(first.split("|")[-1])
        if not country and source in INDIA_SOURCES and city != "Remote":
            country = IN
        if not country and not city and source in INDIA_SOURCES:
            country = IN
        return city, country
    city, country = _from_place((text or "")[:700])
    return city, country


def run_sheet():
    import tracker
    from gspread.utils import rowcol_to_a1
    ws = tracker.open_sheet()
    rows = ws.get_all_values()
    head = rows[0]
    col = {h: i for i, h in enumerate(head)}
    ci, co = col["city"], col["country"]
    data, seen = [], 0
    for n, r in enumerate(rows[1:], start=2):
        r = r + [""] * (len(head) - len(r))
        if r[ci].strip() or r[co].strip() or not r[col["text"]].strip():
            continue
        city, country = locate(r[col["text"]], r[col["source"]])
        if city or country:
            data.append({"range": f"{rowcol_to_a1(n, ci + 1)}:{rowcol_to_a1(n, co + 1)}", "values": [[city, country]]})
        seen += 1
    for i in range(0, len(data), 500):
        ws.batch_update(data[i:i + 500], value_input_option="RAW")
    print(f"city/country written for {len(data)} of {seen} rows without one")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--sheet", action="store_true"); a = ap.parse_args()
    if a.sheet:
        run_sheet()
