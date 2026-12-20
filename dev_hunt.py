"""Hourly, keyless LinkedIn hunt for DEV LEADS: public posts where a company or founder asks for outside build help (an app, an AI agent, a data pipeline, an MVP, a development partner...).
Same engine as the job-post hunt (real headless browser on Yahoo/Bing/Brave, no API, no Apify). Each run takes the next few queries, opens the new posts, keeps those that match a dev pitch
(dev_keywords.txt), and saves them with devleads.save() into the 'dev_leads' tab. Posts already looked at are remembered in the 'post_inbox' tab so none is opened twice."""
import hashlib, json, os, re
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

PER_RUN = int(os.getenv("DEV_HUNT_QUERIES", "6"))
MAX_OPEN = int(os.getenv("DEV_HUNT_MAX_OPEN", "15"))
TAGS = ["#lookingfor #developer #startup", "#needadeveloper", "#mvp #developer #lookingfor", "#aiagency #lookingfor", "#hiringfreelancers #developer", "#lookingfor #aiengineer",
        "#outsourcing #software #lookingfor", "#fractionalcpo", "#automation #lookingforpartner", "#appdevelopment #lookingfor", "#datapipeline #lookingfor", "#saas #mvp #cofounder",
        "#lookingfor #techpartner", "#needawebsite", "#freelancedeveloper #hiring", "#aiagent #lookingfor", "#digitaltransformation #vendor #rfp", "#lookingfor #devteam"]
SEEKER = re.compile(r"open to work|looking for (?:a )?(?:new )?(?:job|role|opportunit)|available for (?:hire|freelance|projects)|my services|dm me for|we offer|we build|hire me", re.I)


def hk(q): return hashlib.md5(q.encode()).hexdigest()


def bank():
    d = os.path.dirname(__file__)
    qs = [l.strip() for l in open(os.path.join(d, "dev_google_queries.txt"), encoding="utf-8") if l.strip() and not l.startswith("#")]
    qs += [l.strip() + " site:linkedin.com/posts" for l in open(os.path.join(d, "dev_social_queries.txt"), encoding="utf-8") if l.strip() and not l.startswith("#")]
    qs += [t + " site:linkedin.com/posts" for t in TAGS]
    return sorted(dict.fromkeys(qs), key=hk)


def slice_for(now, n=PER_RUN):
    qs = bank(); slot = now.timetuple().tm_yday * 24 + now.hour
    return [qs[(slot * n + i) % len(qs)] for i in range(n)]


def main():
    import add_posts, browser_search, devleads, post_inbox, posts_today
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    qs = slice_for(datetime.now(timezone.utc))
    print(f"DEVHUNT {len(qs)} queries (bank {len(bank())}):", *[q[:80] for q in qs], sep="\n   ")
    found = browser_search.search(qs, retries=1, pause=(3, 6))
    key = lambda u: (re.search(r"(?:activity|share|ugcPost)[-:](\d{16,20})", u or "") or [0, (u or "").split("?")[0]])[1]
    inbox = post_inbox.tab(sp)
    try:
        known = {key(r[7]) for r in sp.worksheet("dev_leads").get_all_values()[1:] if len(r) > 7}
    except Exception:
        known = set()
    known |= {key(u) for u in inbox.col_values(1)[1:]}
    fresh = [p for p in found if key(p["link"]) not in known][:MAX_OPEN]
    print(f"DEVHUNT search found {len(found)} posts, {len(fresh)} new")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    leads, memo = [], []
    if fresh:
        pit = devleads.pitches()
        from roles import blocked_company
        opened = {x["url"]: x for x in add_posts.read([p["link"] for p in fresh])}
        for p in fresh:
            x = opened.get(p["link"].split("?")[0]) or next((v for k, v in opened.items() if key(k) == key(p["link"])), None)
            if not x:
                memo.append([p["link"], "", "unreadable", "dev-hunt", now, now, "dev-hunt"]); continue
            text = x["text"]
            em = [e for e in devleads.EMAIL.findall(text) if not devleads.JUNK.search(e)]
            l = devleads.lead("LinkedIn post", f"{x['author']}. {text}", x["url"], email=em[0] if em else "", name=x["author"])
            if SEEKER.search(text[:500]):
                memo.append([x["url"], "", "skipped", "dev-hunt: offers services / job seeker", now, now, "dev-hunt"]); continue
            l["pitch"] = devleads.classify(l, pit)
            if not l["pitch"] or blocked_company(l["company"], l["name"], l["email"], l["text"][:600], l["url"]):
                memo.append([x["url"], "", "skipped", "dev-hunt: no dev pitch", now, now, "dev-hunt"]); continue
            leads.append(l)
            memo.append([x["url"], "", "added", f"dev lead: {l['pitch']}", now, now, "dev-hunt"])
    if leads:
        devleads.save(sp, leads)
    if memo:
        inbox.append_rows(memo, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    print("DEVHUNT done:", {s: sum(1 for r in memo if r[2] == s) for s in ("added", "skipped", "unreadable")})
    posts_today.build(sp)


if __name__ == "__main__":
    main()
