import sys, re
from playwright.sync_api import sync_playwright
url = sys.argv[1]
with sync_playwright() as pw:
    b = pw.chromium.launch(); pg = b.new_page(); pg.goto(url, wait_until="domcontentloaded", timeout=40000); pg.wait_for_timeout(5000)
    print("PROBE url:", pg.url)
    els = pg.eval_on_selector_all("input,select,textarea,button", """e=>e.filter(x=>x.offsetParent!==null||x.type==='file').map(x=>[x.tagName,x.type||'',x.id,(x.getAttribute('role')||''),(x.name||'').slice(0,30),((document.querySelector('label[for="'+x.id+'"]')||{}).innerText||x.getAttribute('aria-label')||'').slice(0,50)].join('|'))""")
    for e in els:
        if re.search(r"date|current|role|school|degree|discipline|company|title|hear|linkedin", e, re.I): print("PROBE", e)
    b.close()
