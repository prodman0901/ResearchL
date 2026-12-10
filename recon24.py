import bigco
o=bigco.microsoft()
print("LIVE ms",len(o),flush=True)
for j in o[:10]: print("LIVE",j["title"],j["location"],j["url"],flush=True)
