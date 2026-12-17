"""Rank the 'no employer link' companies by how reachable they are for auto-apply:
 tier 1 = the company publishes a public ATS board (Greenhouse/Lever/Ashby/SmartRecruiters/Workable/Recruitee...) AND the role is on it right now
 tier 2 = public board found but the role is not listed (expired / different title)
 tier 3 = no public board (own portal / Workday / login required)
Writes tab 'no_link_ranked'."""
import json, os, re, difflib, collections
from concurrent.futures import ThreadPoolExecutor
import gspread
from google.oauth2.service_account import Credentials
import ats, sources
from apply_watch import cat

sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
latest = {}
for r in sp.worksheet("apply_log").get_all_values()[1:]:
    if len(r) > 5 and r[4] != "dry-run ok": latest[r[3]] = r
roles = collections.defaultdict(list)
for r in latest.values():
    if cat(r[4], r[5]) == "no_link": roles[r[1].strip()].append((r[2], r[3]))
known = {}
try:
    for b in sp.worksheet("boards").get_all_values()[1:]:
        if len(b) > 2 and b[1]: known[b[0].strip().lower()] = (b[1], b[2])
except Exception:
    pass
norm = lambda t: " ".join(re.sub(r"[^a-z0-9 ]", " ", (t or "").lower()).split())


def work(item):
    comp, rs = item
    key = comp.lower()
    slug_ats = known.get(key)
    if not slug_ats:
        _, a, s = sources.find_board(comp)
        slug_ats = (a, s) if a else None
    if not slug_ats:
        return [comp, len(rs), 3, "", 0, "", ""]
    a, slug = slug_ats
    try:
        jobs = ats.one(slug)
    except Exception:
        jobs = []
    matched, ex = 0, ""
    for title, _ in rs:
        best, bu = 0.0, ""
        for j in jobs:
            q = difflib.SequenceMatcher(None, norm(title), norm(j.get("title"))).ratio()
            if q > best and j.get("url"): best, bu = q, j["url"]
        if best >= 0.72:
            matched += 1; ex = ex or bu
    return [comp, len(rs), 1 if matched else 2, f"{a}:{slug}", matched, ex, rs[0][0][:70]]


with ThreadPoolExecutor(12) as pool:
    out = list(pool.map(work, roles.items()))
out.sort(key=lambda o: (o[2], -o[4], -o[1]))
rows = [[i + 1, o[0], o[1], {1: "1 role on public career board", 2: "2 board found, role not listed", 3: "3 no public board (own portal / login)"}[o[2]], o[3], o[4], o[5], o[6]] for i, o in enumerate(out)]
H = ["rank", "company", "roles dropped", "tier", "board", "roles found on board", "example link on board", "example role"]
try:
    t = sp.worksheet("no_link_ranked"); t.clear()
except Exception:
    t = sp.add_worksheet("no_link_ranked", len(rows) + 50, len(H))
t.update(range_name="A1", values=[H] + rows, value_input_option="RAW")
c = collections.Counter(o[2] for o in out)
print("RANK companies by tier:", dict(c), "| roles found on boards:", sum(o[4] for o in out), "| roles in tier 3:", sum(o[1] for o in out if o[2] == 3))
for o in out[:25]:
    print(f"RANK| T{o[2]} | found {o[4]}/{o[1]} | {o[0]} | {o[3]}")
