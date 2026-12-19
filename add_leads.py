"""Add hand-verified LinkedIn hiring posts to Sheet1 through the normal path (same row builder, geo, column order, email queue).
Content below is only what was read on each post's page; nothing is invented. Skips any post_url already in the sheet."""
import json, os, sys
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

import tracker, geo
from tracker import LEGACY, reorder, to_row

LEADS = [
    {"url": "https://www.linkedin.com/posts/sanchi-jaiswal-025793450_hiring-productmanagement-productmanager-activity-7537574764287094784-2WUW",
     "author": "Sanchi Jaiswal", "profile": "https://www.linkedin.com/in/sanchi-jaiswal-025793450",
     "text": "WE ARE HIRING | PRODUCT MANAGER & ASSOCIATE PRODUCT MANAGER | BANGALORE. Pronto is expanding its Product team and looking for talented professionals to join its growing team in Bangalore. Contact: careers@withpronto.com"},
    {"url": "https://www.linkedin.com/posts/mahith-kota-8907b31aa_were-hiring-product-manager-we-are-share-7535663997921140736-v1Q0",
     "author": "Mahith Kota", "profile": "https://www.linkedin.com/in/mahith-kota-8907b31aa",
     "text": "We're Hiring | Product Manager. We are looking for a Product Manager to join our team. Location: Bangalore. Work Mode: Hybrid (3 days work from office). Joining: Immediate joiners preferred. Preferred experience: Digital Banking, DIY (Do-It-Yourself) banking, strong product management and stakeholder management skills."},
    {"url": "https://www.linkedin.com/posts/mohammedismailk_hiring-engineering-bangalorejobs-share-7533871917276098561-by0p",
     "author": "Mohammed Ismail K", "profile": "https://www.linkedin.com/in/mohammedismailk",
     "text": "Hiring product managers and analytics at JioHotstar, Bangalore. Build for a billion screens. Join us in shaping the future of streaming across Product and Analytics: scale AI-driven streaming experiences for one of the world's largest streaming platforms. Contact: 8123748582"},
    {"url": "https://www.linkedin.com/posts/manisha-kannojia-160474251_hiring-productmanager-productmanagement-share-7538915211806679040-MAjJ/",
     "author": "Manisha Kannojia", "profile": "https://www.linkedin.com/in/manisha-kannojia-160474251",
     "text": "We're Hiring | Product Manager | Bangalore. We are looking for an ambitious and result-oriented Product Manager from a Tier 1 institute with hands-on experience driving 0-to-1 product journeys, 3+ years. Contact: talentfusion@flairchase.com"},
]


def posted(url):
    import re
    m = re.search(r"(?:activity|share)[-:](\d{18,19})", url)
    return datetime.fromtimestamp((int(m.group(1)) >> 22) / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M") if m else ""


def main():
    ws = tracker.open_sheet()
    header = ws.row_values(1)
    have = set(ws.col_values(tracker.sheet_col(ws, "post_url")))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    rows = []
    for L in LEADS:
        p = {"content": L["text"], "postedAt": posted(L["url"]), "author": {"name": L["author"], "linkedinUrl": L["profile"]},
             "linkedinUrl": L["url"], "engagement": {}}
        rows.append((L["url"] in have, to_row("verified-lead", p, now)))
    if not rows:
        print("nothing to add"); return
    TEXT, SRC, LINK = LEGACY.index("text"), LEGACY.index("source"), LEGACY.index("resume_link")
    flags = [f for f, _ in rows]
    rows = [r[:LINK] + [""] * (LINK - len(r)) + [""] + list(geo.locate(r[TEXT], r[SRC])) + ["", "", ""] for _, r in rows]
    rows = reorder(rows, header)
    fresh = [r for r, there in zip(rows, flags) if not there]
    if fresh:
        ws.append_rows(fresh, value_input_option="RAW")
    print(f"Added {len(fresh)} new leads to Sheet1 ({len(rows) - len(fresh)} were already there); offering all {len(rows)} to the email queue")
    from mailer import send_applications                # the normal queue: only posts with an email and a product headline get a first email, spread over the day
    out = send_applications(ws.spreadsheet, rows, header)
    tracker.sync_status(ws, out)


if __name__ == "__main__":
    main()
