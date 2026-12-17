"""Read-only check of each new source: counts, India count, 3 sample titles. Writes nothing to the sheet."""
import os, traceback
os.environ.setdefault("JOB_LIMIT", "10")
import more_sources as m
for name, fn in m.SOURCES:
    try:
        r = fn()
    except Exception:
        traceback.print_exc(); r = []
    ind = [j for j in r if m.INDIA_ONLY.search(j["location"] or "")]
    print(f"== {name}: raw={m.LAST_RAW['n']} product roles={len(r)} india={len(ind)}")
    for j in (ind + r)[:3]:
        print(f"   - {j['title']} @ {j['company']} [{j['location']}] {j['url'][:80]}")
