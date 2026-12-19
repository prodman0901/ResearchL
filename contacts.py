"""Company contact book for Apollo.
  python contacts.py export   -> tab 'apollo_targets' + apollo_targets.csv : companies we have roles for but no contact yet
  python contacts.py import   -> reads tab 'apollo_import' (paste the Apollo CSV export there) into tab 'apollo_contacts'
Contacts in 'apollo_contacts' are used automatically by the daily run (sources.company_contacts): a company already in the
book is never exported again, and its recruiter / hiring emails go on that company's job rows."""
import csv, re, sys
from datetime import datetime, timezone

TARGETS, BOOK, IMPORT = "apollo_targets", "apollo_contacts", "apollo_import"
BOOK_HEADER = ["company", "domain", "first_name", "last_name", "title", "email", "linkedin", "added"]
SEARCH_TITLES = "Recruiter; Talent Acquisition; HR Manager; Head of People; Hiring Manager; Head of Product; CPO; Founder; CEO"
BAD_EMAIL = re.compile(r"^(|unavailable|n/?a|none|-)$|email_not_unlocked|not.?found", re.I)
# who to email first: recruiting / HR, then product leadership, then founders
RANK = [(r"recruit|talent|sourc|hiring|staffing|\bhr\b|human resources|people|\bhrbp\b", 0), (r"product|\bcpo\b|\bhead\b|director|vp\b|chief|\bcto\b", 1),
        (r"founder|\bceo\b|owner|managing", 2)]


def _tab(sp, name, header):
    try:
        return sp.worksheet(name)
    except Exception:
        t = sp.add_worksheet(name, 3000, len(header))
        t.update(range_name="A1", values=[header])
        return t


def _rank(title):
    for pat, r in RANK:
        if re.search(pat, title or "", re.I):
            return r
    return 3


def book_emails(spreadsheet):
    """{company_lower: [emails]} from the contact book, best contacts first, at most 3 per company."""
    try:
        vals = spreadsheet.worksheet(BOOK).get_all_values()[1:]
    except Exception:
        return {}
    by = {}
    for r in vals:
        r = r + [""] * 8
        if r[0] and "@" in r[5]:
            by.setdefault(r[0].strip().lower(), []).append((_rank(r[4]), r[5].strip().lower()))
    return {k: list(dict.fromkeys(e for _, e in sorted(v)))[:3] for k, v in by.items()}


def export(spreadsheet):
    import sources, tracker
    ws = spreadsheet.sheet1
    rows = ws.get_all_values()
    h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    have = book_emails(spreadsheet)
    try:
        doms = {r[0].strip().lower(): r[1] for r in spreadsheet.worksheet("company_contacts").get_all_values()[1:] if r and len(r) > 1}
    except Exception:
        doms = {}
    comp = {}
    for r in rows[1:]:
        r = r + [""] * len(h)
        c = r[ix["company"]].strip()
        if not c or not r[ix["source"]] or "post" in r[ix["source"]].lower():
            continue
        k = c.lower()
        if k in have:                                  # already in the book: never ask for it again
            continue
        d = comp.setdefault(k, {"company": c, "roles": 0, "sample": "", "url": ""})
        d["roles"] += 1
        if not d["sample"]:
            d["sample"] = (r[ix["text"]].split("|")[0] or "").strip()[:80]
            d["url"] = r[ix["post_url"]]
    out = []
    for k, d in sorted(comp.items(), key=lambda kv: -kv[1]["roles"]):
        dom = doms.get(k) or ""
        out.append([d["company"], dom, d["roles"], d["sample"], d["url"], SEARCH_TITLES])
    head = ["Company", "Domain", "Open roles", "Sample role", "Role link", "Search these titles in Apollo"]
    tab = _tab(spreadsheet, TARGETS, head)
    tab.clear(); tab.update(range_name="A1", values=[head] + out, value_input_option="RAW")
    with open("apollo_targets.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(head); w.writerows(out)
    print(f"Apollo targets: {len(out)} companies without contacts ({len(have)} already in the book) -> tab '{TARGETS}' and apollo_targets.csv")


def _col(hdr, *names):
    for i, c in enumerate(hdr):
        if c.strip().lower() in names:
            return i
    return -1


def import_book(spreadsheet):
    try:
        raw = spreadsheet.worksheet(IMPORT).get_all_values()
    except Exception:
        print(f"Create a tab named '{IMPORT}' and paste the Apollo export (with its header row) into it."); return
    if len(raw) < 2:
        print(f"Tab '{IMPORT}' is empty."); return
    hd = raw[0]
    c = {"first": _col(hd, "first name", "first_name"), "last": _col(hd, "last name", "last_name"), "title": _col(hd, "title", "job title"),
         "company": _col(hd, "company", "company name", "company name for emails", "organization name"),
         "email": _col(hd, "email", "email address", "work email"),
         "linkedin": _col(hd, "person linkedin url", "linkedin url", "linkedin"),
         "domain": _col(hd, "website", "company domain", "domain", "company website")}
    if c["email"] < 0 or c["company"] < 0:
        print("Could not find 'Email' and 'Company' columns in the import tab."); return
    book = _tab(spreadsheet, BOOK, BOOK_HEADER)
    seen = {r[5].strip().lower() for r in book.get_all_values()[1:] if len(r) > 5}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    g = lambda r, k: r[c[k]].strip() if c[k] >= 0 and c[k] < len(r) else ""
    new = []
    for r in raw[1:]:
        em = g(r, "email").lower()
        if BAD_EMAIL.search(em) or "@" not in em or em in seen:
            continue
        seen.add(em)
        dom = re.sub(r"^https?://(www\.)?|/.*$", "", g(r, "domain"))
        new.append([g(r, "company"), dom, g(r, "first"), g(r, "last"), g(r, "title"), em, g(r, "linkedin"), today])
    if new:
        book.append_rows(new, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    print(f"Apollo import: {len(raw) - 1} rows read, {len(new)} new contacts added, {len(raw) - 1 - len(new)} skipped (duplicate / no email)")


def stats(spreadsheet):
    """Rows scraped today (UTC) and how many have an email, by source."""
    rows = spreadsheet.sheet1.get_all_values()
    h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    tot, em, by = 0, 0, {}
    for r in rows[1:]:
        r = r + [""] * len(h)
        if not r[ix["scraped_at"]].startswith(today):
            continue
        tot += 1
        src = r[ix["source"]] or "?"
        d = by.setdefault(src, [0, 0]); d[0] += 1
        if r[ix["emails"]].strip():
            em += 1; d[1] += 1
    print(f"Today ({today} UTC): {tot} rows added, {em} with an email")
    for k, (a, b) in sorted(by.items(), key=lambda kv: -kv[1][1])[:25]:
        print(f"  {k}: {a} rows, {b} with email")


if __name__ == "__main__":
    import tracker
    sp = tracker.open_sheet().spreadsheet
    {"export": export, "import": import_book, "stats": stats}[sys.argv[1]](sp)
