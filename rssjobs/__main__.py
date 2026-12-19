"""python -m rssjobs  -> read-only test run: collects, prints the jobs and per-feed health, writes only the local SQLite file."""
import rssjobs
jobs = rssjobs.collect(None, dry=True)
for j in jobs[:25]:
    print("JOB", j["source"][:26], "|", j["title"][:60], "|", j["company"][:24], "|", j["location"][:20], "|", j["exp"][:14], "|", j["url"][:80])
