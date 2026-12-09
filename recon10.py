import portals as P
ts=["product manager","technical product manager"]
for fn,a in ((P.workinestonia_browser,(ts,)),(P.findajob_uk,(ts,))):
    try:
        o=fn(*a); print("LIVE",fn.__name__,len(o),[(j["title"],j["company"],j["url"][:60]) for j in o[:5]],flush=True)
    except Exception as e: print("LIVE",fn.__name__,"ERR",repr(e),flush=True)
