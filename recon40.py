import csv, devleads
import os
got=devleads.portal_tenders()
print("R40 total",len(got))
sl=[l for l in got if l["country"]=="Saint Lucia"]
print("R40 saint lucia",len(sl))
for l in sl: print("R40",l["text"][:90],l["url"],l["email"])
print("R40 has880",any("view/880" in l["url"] for l in got))
