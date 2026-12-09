"""One-off: look at the shape of the JSON job feeds found by recon2."""
import json, requests
UA = {"User-Agent": "Mozilla/5.0 (compatible; job-research/1.0)", "Accept": "application/json", "Accept-Language": "en"}
TESTS = [
 ("LU", "https://jobs.workinluxembourg.com/api/job-boards/offers?page=0", {}),
 ("LU2", "https://jobs.workinluxembourg.com/api/job-boards/offers?page=0&q=product%20manager", {}),
 ("LT", "https://jobs.workinlithuania.com/api/job-offers?sort=-created_at", {}),
 ("LT2", "https://jobs.workinlithuania.com/api/job-offers?sort=-created_at&search=product%20manager", {}),
 ("DK", "https://workindenmark.jobnet.dk/bff/FindJob/Search?resultsPerPage=10&pageNumber=1&orderType=BestMatch&kmRadius=50&searchString=product%20manager", {}),
 ("IE", "https://jobsireland.ie/api/jobs?limit=30&offset=0", {}),
 ("IE2", "https://jobsireland.ie/api/jobs?limit=30&offset=0&keyword=product%20manager", {}),
 ("FI", "https://www.workinfinland.com/api/jobs/?limit=12&page=1", {}),
 ("FI2", "https://www.workinfinland.com/api/jobs/?limit=12&page=1&word=product%20manager", {}),
 ("SE", "https://jobs.workinsweden.com/jobs/?s=product+manager", {}),
 ("NO", "https://arbeidsplassen.nav.no/stillinger?q=product%20manager", {}),
]
def shape(o, depth=0):
    if isinstance(o, dict):
        return "{" + ", ".join(f"{k}:{shape(v, depth+1) if depth < 1 else type(v).__name__}" for k, v in list(o.items())[:14]) + "}"
    if isinstance(o, list):
        return f"[{len(o)}x " + (shape(o[0], depth+1) if o else "") + "]"
    return type(o).__name__
for k, u, h in TESTS:
    try:
        r = requests.get(u, headers={**UA, **h}, timeout=30)
    except Exception as e:
        print(f"## {k} FAILED {str(e)[:80]}"); continue
    ct = r.headers.get("content-type", "")
    print(f"## {k} {r.status_code} {ct[:30]} {len(r.text)}B")
    if "json" in ct:
        try:
            j = r.json()
        except Exception:
            print("   bad json"); continue
        print("   SHAPE", shape(j)[:700])
        arr = j if isinstance(j, list) else next((v for v in j.values() if isinstance(v, list) and v), None) if isinstance(j, dict) else None
        if arr:
            print("   ITEM", json.dumps(arr[0], ensure_ascii=False)[:900])
    else:
        import re
        links = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', r.text, re.S)
        sel = [(h2, re.sub(r"<[^>]+>|\s+", " ", t).strip()[:60]) for h2, t in links if ("/jobs/" in h2 and k == "SE") or ("/stilling/" in h2 and k == "NO")]
        print(f"   {len(sel)} job links; sample:", sel[:3])
