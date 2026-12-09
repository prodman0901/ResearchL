import ats
ats_slugs = ats.slugs(); print("LIVE slugs", len(ats_slugs), flush=True)
j = ats.collect()
from collections import Counter
print("LIVE ats total", len(j), Counter(x["source"] if "source" in x else x.get("board","?") for x in j).most_common(5), flush=True)
for x in j[:8]: print("LIVE", x["title"], "|", x["company"], "|", x["location"], flush=True)
