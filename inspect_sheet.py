import json, os, collections
import gspread
from google.oauth2.service_account import Credentials
import clean_sheet as cs, tracker
H, L = tracker.HEADER, tracker.LEGACY
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
for w in sp.worksheets():
    if not w.title.lower().startswith(("sheet1", "backup")):
        continue
    v = w.get_all_values()
    kinds = collections.Counter(cs.classify(r) for r in v)
    urls = set(); res = st = 0; mx = ""
    for r in v:
        k = cs.classify(r)
        if k not in ("new", "old"): continue
        o = (r + [""] * 27)
        pu = o[H.index("post_url")] if k == "new" else o[L.index("post_url")]
        urls.add(pu)
        res += bool(o[H.index("resume_link")] if k == "new" else o[L.index("resume_link")])
        s = o[H.index("status")] if k == "new" else o[L.index("status")]
        st += bool(s.strip())
        sc = o[H.index("scraped_at")] if k == "new" else o[0]
        mx = max(mx, sc)
    print(f"TAB idx={w.index} {w.title!r} rows={len(v)} kinds={dict(kinds)} uniq_urls={len(urls)} with_resume={res} with_status={st} newest_scrape={mx}")
    hdr_pos = [i for i, r in enumerate(v) if cs.classify(r) == "header"]
    print("   header rows at", hdr_pos[:5])
print("sheet1 property ->", sp.sheet1.title)
