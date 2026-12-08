"""Daily LinkedIn keyword post tracker: Apify -> Google Sheet (deduped by post URL)."""
import json, os, re, sys
from datetime import datetime, timezone

import gspread
from apify_client import ApifyClient
from google.oauth2.service_account import Credentials

ACTOR = "harvestapi/linkedin-post-search"
HEADER = ["scraped_at", "keyword", "posted_at", "author", "author_url",
          "reach_via", "emails", "phones", "apply_links", "contact_found",
          "text", "likes", "comments", "shares", "post_url"]

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 10+ digits, optional +country code, spaces/dashes/dots/brackets allowed
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?){2,4}\d{2,4}(?!\d)")
URL_RE = re.compile(r"https?://[^\s)>\]]+")


def extract_contacts(text):
    emails = sorted(set(EMAIL_RE.findall(text)))
    phones = sorted({re.sub(r"^[^\d+]+", "", re.sub(r"\s+", " ", m.strip())) for m in PHONE_RE.findall(text)
                     if 10 <= len(re.sub(r"\D", "", m)) <= 13})
    links = sorted({u.rstrip(".,") for u in URL_RE.findall(text)
                    if "linkedin.com/posts" not in u and "linkedin.com/feed" not in u})
    return emails, phones, links
POSTED_LIMIT = os.getenv("POSTED_LIMIT", "24h")   # use "week" for the first backfill
MAX_POSTS = int(os.getenv("MAX_POSTS", "30"))     # per keyword, caps cost


HEAD = 300   # the role/title is almost always in the first lines of a hiring post
RELEVANT_RE = re.compile(r"product manage|product owner|\bPM-?2\b|\bGPM\b", re.I)
SEEKER_RE = re.compile(r"open ?to ?work|looking for (a |my )?(new |next )?(role|job|opportunit)|hire me"
                       r"|if you(?:'re| are) hiring|open to opportunities|my portfolio", re.I)
JUNIOR_RE = re.compile(r"associate product|\bAPM\b|\bintern(ship)?s?\b|\btrainee\b|\bfreshers?\b", re.I)
NOISE_RE = re.compile(r"bootcamp|career coach|webinar|career mapping|job discovery platform"
                      r"|pharma|therapy area|gynecolog|cardio-?diabet|\bderma\b|brand marketing|credit policy", re.I)


def keep(post):
    """Keep real PM hiring posts. Drop job seekers, junior roles, coaching ads and
    job-board digests (posts that list many links or many emails)."""
    text = post.get("content") or ""
    head = text[:HEAD]
    return (bool(RELEVANT_RE.search(head)) and not SEEKER_RE.search(text)
            and not JUNIOR_RE.search(head) and not NOISE_RE.search(text)
            and len(URL_RE.findall(text)) < 6 and len(set(EMAIL_RE.findall(text))) <= 5)


def load_keywords(path="keywords.txt"):
    with open(path) as f:
        return [l.strip() for l in f if l.strip() and not l.startswith("#")]


def g(d, *path, default=""):
    for p in path:
        if not isinstance(d, dict):
            return default
        d = d.get(p)
    return default if d is None else d


def fetch(keyword):
    client = ApifyClient(os.environ["APIFY_TOKEN"])
    run = client.actor(ACTOR).call(run_input={
        "searchQueries": [keyword], "maxPosts": MAX_POSTS,
        "postedLimit": POSTED_LIMIT, "sortBy": "date",
    })
    ds = getattr(run, "default_dataset_id", None) or run["defaultDatasetId"]  # client >=2 returns an object
    return list(client.dataset(ds).iterate_items())


def to_row(keyword, p, now):
    # Field names are defensive: verify against a real item on first run.
    text = g(p, "content") or ""
    emails, phones, links = extract_contacts(text)
    reach = ("Email" if emails else "Call/WhatsApp" if phones
             else "Apply link" if links else "DM author on LinkedIn")
    return [now, keyword,
            g(p, "postedAt", "date") or g(p, "postedAt"),
            g(p, "author", "name"), g(p, "author", "linkedinUrl"),
            reach, ", ".join(emails), ", ".join(phones), ", ".join(links),
            "yes" if (emails or phones) else "no",
            text[:5000],
            g(p, "engagement", "likes", default=0),
            g(p, "engagement", "comments", default=0),
            g(p, "engagement", "shares", default=0),
            g(p, "linkedinUrl")]


def open_sheet():
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    ws = gspread.authorize(creds).open_by_key(os.environ["GOOGLE_SHEET_ID"]).sheet1
    first = ws.row_values(1)
    if first != HEADER:                      # make sure row 1 is always the header
        if not any(c.strip() for c in first):
            ws.update(range_name="A1", values=[HEADER])   # empty/blank first row
        else:
            ws.insert_row(HEADER, 1)                      # data already there: push it down
        ws.freeze(rows=1)
    return ws


def main():
    ws = open_sheet()
    seen = set(ws.col_values(HEADER.index("post_url") + 1))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    new_rows, seen_text = [], set()
    for kw in load_keywords():
        try:
            posts = fetch(kw)
        except Exception as e:  # one bad keyword shouldn't kill the run
            print(f"[warn] {kw!r} failed: {e}", file=sys.stderr)
            continue
        added = 0
        posts = [p for p in posts if keep(p)]
        for p in posts:
            key = re.sub(r"\W+", "", (p.get("content") or "").lower())[:150]
            if key in seen_text:             # same text re-posted by someone else
                continue
            seen_text.add(key)
            row = to_row(kw, p, now)
            url = row[-1]
            if url and url not in seen:
                seen.add(url); new_rows.append(row); added += 1
        print(f"{kw!r}: {len(posts)} relevant, {added} new")
    if new_rows:
        ws.append_rows(new_rows, value_input_option="RAW")
    if os.getenv("ENABLE_MAILER", "false").lower() == "true":  # runs even with no new rows (follow-ups)
        from mailer import send_applications
        send_applications(ws.spreadsheet, new_rows, HEADER)
    print(f"Appended {len(new_rows)} rows")


if __name__ == "__main__":
    main()
