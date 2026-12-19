"""RSS job discovery: Source manager -> Feed collector -> Normalizer -> Job classifier -> Entity extractor -> Deduplication -> SQLite history
-> (sources.job dicts for the existing Google Sheets exporter in tracker.add_jobs) + monitoring. No model, no paid API."""
import hashlib, os, re, sys
from . import db, feeds, collector, normalize, classify, extract, monitor, posts as lp, history


LI_ONLY = os.getenv("RSS_LINKEDIN_ONLY", "true").lower() == "true"            # false = also keep job-board / news links
LI_POST = re.compile(r"linkedin\.com/(posts|feed/update)/", re.I)


def _dupkey(company, role):
    k = re.sub(r"\W+", "", f"{company}{role}".lower())
    return k[:120] if company else ""


def collect(spreadsheet=None, dry=False):
    """Return new job dicts (same shape as sources.job). Never raises."""
    from sources import job
    out = []
    try:
        c = db.connect()
        flist = feeds.load()
        for f in flist:
            try:
                st = db.feed_state(c, f["url"])
                raw, etag, mod = collector.fetch(f, st)
                db.feed_ok(c, f["url"], f["name"], etag, mod)
            except Exception as e:
                db.feed_fail(c, f["url"], f["name"], f"{type(e).__name__}: {e}")
                db.log_run(c, f["name"], 0, 0, 0, str(e))
                print(f"[warn] rss feed {f['name']}: {str(e)[:100]}", file=sys.stderr)
                continue
            new = kept = 0
            for e in raw:
                it = normalize.entry(e, f)
                if not it["link"] or not it["title"]:
                    continue
                if LI_ONLY and not LI_POST.search(it["link"]):
                    continue                                                  # the goal is LinkedIn hiring posts: other links are ignored
                if LI_POST.search(it["link"]):                                    # a LinkedIn post: one POST record, any number of JOB records
                    p = lp.parse(it["link"], f"{it['title']}. {it['text']}", it["title"], source=f["name"], query=f["url"][:120])
                    status = db.store_post(c, p, relevant=lp.relevant)
                    new += status == "new"
                    if status == "new" and p["is_hiring"]:
                        for j in p["jobs"]:
                            if lp.relevant(j):
                                kept += 1
                                out.append(job("LinkedIn post", j["role"], j.get("company") or p["company"], j.get("location", ""), it["ts"], it["link"], j.get("application_url", ""), p["text"], j.get("experience", "")))
                    continue
                uid = hashlib.sha1(it["link"].encode()).hexdigest()
                ok, why = classify.is_job(it)
                x = extract.extract(it) if ok else {}
                key = _dupkey(x.get("company", ""), x.get("role", "")) if ok else ""
                if db.seen(c, uid, key):
                    continue
                new += 1
                db.add_entry(c, uid, key, f["name"], {**it, **x}, "kept" if ok else f"skip: {why}")
                if not ok:
                    continue
                kept += 1
                out.append(job("LinkedIn post" if LI_POST.search(it["link"]) else f"RSS: {f['name']}"[:40], x["role"] or it["title"], x["company"], x["location"], it["ts"], it["link"], "", it["text"], x["exp"]))
            db.log_run(c, f["name"], len(raw), new, kept)
        c.commit()
        if not dry and spreadsheet is not None:
            history.export(spreadsheet, c)
        monitor.report(c, None if dry else spreadsheet)
        c.commit()
        print(f"rssjobs: {len(flist)} feeds, {len(out)} new job entries")
    except Exception as e:
        print(f"[warn] rssjobs failed: {type(e).__name__}: {e}", file=sys.stderr)
    return out
