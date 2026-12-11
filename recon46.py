import sources, time
t=time.time()
import os
os.environ["LI_WORLD_PER_COUNTRY"]="2"
r=sources.linkedin_world()
print("R46 jobs",len(r),f"{time.time()-t:.0f}s")
by={}
for j in r: by[j["location"].split(",")[-1].strip()]=by.get(j["location"].split(",")[-1].strip(),0)+1
print("R46 by place",dict(sorted(by.items(),key=lambda x:-x[1])[:15]))
for j in r[:5]: print("R46",j["title"],"|",j["company"],"|",j["location"])
