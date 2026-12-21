"""Follow the people who keep posting Product Manager jobs. LinkedIn cannot be followed from a server (no login), so instead we
  1. rank authors in Sheet1 by how many apply-worthy PM posts they have shared (tab 'pm_job_posters'), and
  2. search for each top poster's newest posts by name through the same browser search the hunt uses, opening and adding new ones.
Run daily by watch-sources.yml."""
import collections, json, os, re
import gspread
from google.oauth2.service_account import Credentials

TAB, TOP = "pm_job_posters", int(os.getenv("POSTERS_TOP", "30"))
HEAD = ["author", "profile", "pm_posts", "last_seen", "company_hint"]


def posters(allv):
    h = allv[0]; ix = {c: i for i, c in enumerate(h)}
    g = lambda r, c: (r + [""] * len(h))[ix[c]].strip() if c in ix else ""
    by = collections.defaultdict(lambda: {"n": 0, "last": "", "profile": "", "co": collections.Counter(), "name": ""})
    for r in allv[1:]:
        if "linkedin.com/" not in g(r, "post_url") or not g(r, "author"):
            continue
        name = re.sub(r"\s+\d[\d,]*\s+(followers?|connections?).*$", "", g(r, "author"), flags=re.I).strip()
        if len(name.split()) < 2 or len(name) > 40 or re.search(r"hiring|jobs?|careers?|recruit|talent|team|hr\b|product hub|pm ", name, re.I) and False:
            continue
        k = g(r, "author_url") or name.lower()
        d = by[k]; d["n"] += 1; d["name"] = name; d["profile"] = g(r, "author_url") or d["profile"]
        d["last"] = max(d["last"], g(r, "scraped_at")); d["co"][g(r, "company")] += 1
    out = [(d["n"], d["last"], d["name"], d["profile"], d["co"].most_common(1)[0][0] if d["co"] else "") for d in by.values() if d["n"] >= 2]
    return sorted(out, reverse=True)[:TOP]


def main():
    import post_hunt
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    top = posters(sp.sheet1.get_all_values())
    print(f"POSTERS {len(top)} authors with 2+ PM job posts:", "; ".join(f"{n} x{c}" for c, _, n, _, _ in top[:15]))
    try:
        ws = sp.worksheet(TAB)
    except gspread.WorksheetNotFound:
        ws = sp.add_worksheet(TAB, 200, len(HEAD))
    ws.clear(); ws.update(range_name="A1", values=[HEAD] + [[n, pr, c, last, co] for c, last, n, pr, co in top])
    if not top:
        return
    qs = []
    for _, _, n, _, _ in top:
        qs.append(f"{n} hiring product manager site:linkedin.com/posts")
        qs.append(f"{n} #hiring #productmanager linkedin")
    post_hunt.main(qs[:int(os.getenv("POSTER_QUERIES", "24"))])


if __name__ == "__main__":
    main()
