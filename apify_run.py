"""Apify LinkedIn post search for Product Manager roles in India, run on its own schedule (apify-posts.yml). Job leads only; dev leads never use Apify.
Posts go through the same checks as every other post (add_posts.process): India, apply-worthy PM role, no pharma / junior / 5+ years."""
import os, re, sys
import apify_posts, add_posts, tracker

def main():
    try:
        _main()
    finally:                                                    # spend is recorded even when the run crashes, so retries never overshoot the daily cap
        try:
            if tracker.RUN['apify_usd'] and not _RECORDED[0]:
                import apify_posts
                apify_posts.record_spend(tracker.open_sheet().spreadsheet, tracker.RUN['apify_usd'], 'apify-posts (crashed)')
        except Exception:
            pass


_RECORDED = [False]


def _main():
    os.environ.setdefault("LENIENT_ADD", "yes"); os.environ.setdefault("APIFY_NO_CITY", "yes")      # no city in the search: a post with no place named is kept unless it names one abroad
    if os.getenv("USE_APIFY", "false").lower() != "true" or not os.getenv("APIFY_TOKEN"):
        print("Apify is off (USE_APIFY / APIFY_TOKEN): nothing to do"); return
    ws = tracker.open_sheet(); sp = ws.spreadsheet
    left = apify_posts.remaining_today(sp)
    if left < 0.03:
        print(f"APIFYCAP daily cap ${apify_posts.DAILY_USD:.2f} reached (spent ${apify_posts.spent_today(sp):.2f} today): no Apify run until tomorrow"); return
    apify_posts.BUDGET_USD = min(apify_posts.BUDGET_USD, left)
    import post_hunt                                         # the hunt's query banks (role x city x domain x experience, and hashtag forms) give Apify far more different searches than keywords.txt
    strip = lambda q: re.sub(r"\s*site:\S+", "", q).strip()          # the hunt's queries end in 'site:linkedin.com/posts', which is for web search, not for LinkedIn's own search
    roles = ["product manager", "senior product manager", "technical product manager", "AI product manager", "product owner", "product manager II"]
    forms = ['"hiring" "{r}" India', '"we\'re hiring" "{r}" India', '"{r}" India "years of experience"', '"{r}" "immediate joiners"', '"{r}" India CTC LPA hiring', '"opening for" "{r}" India', '"{r}" India hiring fintech', '"{r}" India hiring SaaS']
    nocity = [f.format(r=role) for f in forms for role in roles]       # phrase searches with no city: LinkedIn returns these far more often than stacked hashtags
    pool = list(dict.fromkeys(nocity + tracker.load_keywords() + [strip(q) for q in post_hunt.tag_bank() + post_hunt.bank()]))     # searches without a city come first
    kws = apify_posts.plan(sp, pool)
    print(f"Apify LinkedIn post queries this run: {len(kws)} (budget ${apify_posts.BUDGET_USD})")
    results, seen, got = {}, {}, 0
    for kw in kws:
        if tracker.RUN["apify_usd"] >= apify_posts.BUDGET_USD:
            print(f"[warn] budget ${apify_posts.BUDGET_USD} reached after {len(results)} queries"); break
        try:
            posts = tracker.fetch(kw)
        except Exception as e:
            print(f"[warn] {kw!r} failed: {str(e)[:120]}")
            if any(w in str(e).lower() for w in ("credit", "limit", "402", "payment", "quota", "insufficient")): break
            continue
        good = 0
        for p in posts:
            if not tracker.keep(p):
                continue
            ok, P, rel = apify_posts.check(p)
            url = tracker.g(p, "linkedinUrl")
            if ok and url and url not in seen:
                seen[url] = dict(src=url, url=url, title="", text=tracker.g(p, "content") or "", author=tracker.g(p, "author", "name") or "", profile=tracker.g(p, "author", "linkedinUrl") or "")
                good += 1
        results[kw] = (len(posts), good); got += len(posts)
        print(f"{kw!r}: {len(posts)} fetched, {good} pass the first check")
    apify_posts.record(sp, results)
    apify_posts.record_spend(sp, tracker.RUN["apify_usd"], "apify-posts"); _RECORDED[0] = True
    print(f"APIFYCAP spent today ${apify_posts.spent_today(sp):.2f} of ${apify_posts.DAILY_USD:.2f}")
    print(f"Apify spend this run: ${tracker.RUN['apify_usd']:.3f}; {got} posts fetched, {len(seen)} to check")
    if seen:
        add_posts.process(list(seen.values()), True, len(seen))

if __name__ == "__main__":
    main()
