# Where the vacancies actually are (checked 8 Dec 2026)

Checked = opened the page and read its links. Scraped = a scraper in this repo reads it.

| Country | Vacancy page | Notes | Scraped |
|---|---|---|---|
| Luxembourg | https://jobs.workinluxembourg.com/offers | Plain HTML, 10 per page, ~600 offers | yes (portals.workinluxembourg) |
| Finland | https://www.workinfinland.com/en/open-jobs/ | Listing is drawn by script (AddSearch / Jobly) | no |
| Netherlands | https://www.welcome-to-nl.nl/jobs/ | Listing is drawn by script | no |
| Estonia | https://workinestonia.com/job/ | Feeds cv.ee, cvkeskus.ee, Bolt careers; search `?job-s=` | no |
| Austria | https://www.workinaustria.com/en/employees/jobs | Script-driven | no |
| Lithuania | https://jobs.workinlithuania.com/?sort=-created_at | Separate job site | no |
| Germany | https://www.make-it-in-germany.com/en/working-in-germany/job-listings | Plus Bundesagentur (blocks GitHub, 403); Adzuna DE used instead | via Adzuna |
| Denmark | https://workindenmark.jobnet.dk/ | Jobnet | no |
| Ireland | https://jobsireland.ie/ | App with an API at /api/ | no |
| Japan | https://www.jetro.go.jp/en/hrportal/findjob/ | Points to external job sites | no |
| Singapore | https://www.mycareersfuture.gov.sg/ | Public JSON API | yes |
| EU | https://eures.europa.eu/ | Public search endpoint | yes |
| No job list (guides only) | Iceland (links to vinnumalastofnun.is/en), Belgium, Czechia, Australia (Smart Move) | | n/a |

## International career portals (second list)
| Portal | Status |
|---|---|
| Y Combinator Jobs | Scraped: server-rendered pages `ycombinator.com/jobs/role/product-manager` (+ /remote, /location/india) |
| EURES | Scraped (public search endpoint, 20 jobs per search on the first probe) |
| We Work Remotely | Scraped (RSS, 231 jobs on the first probe) |
| Remotive | Scraped (already in sources.py) |
| LinkedIn Jobs | Free library is blocked (429) from GitHub; falls back to Apify |
| Glassdoor | Blocks scraping; Apify only, and it is mainly salary research |
| Wellfound | Blocks scraping; Apify only |
| Welcome to the Jungle / Otta | Not built: its search is a private API I could not verify |
| EURAXESS | Not built: research and academic posts, mostly not PM roles |


## Status after browser/API scrapers (Dec 2026)
| Country | Status |
|---|---|
| Norway, Sweden, Lithuania, Ireland, Finland | Working (plain requests) |
| Austria | Working (Solr JSON, plain requests) |
| Luxembourg, Denmark, Estonia, UK (Find a job) | Working via headless Chromium on the GitHub runner |
| Netherlands | Page loads but jobs come from a search service whose key is issued to the page; not scraped |
| Malta | Opens in a browser (2,235 jobs); list scraper not built yet |
| Germany, startupjobs.com | Time out / captcha even in a browser; Adzuna DE covers Germany once the free key is set |
| Latvia | Cloudflare block, also in a browser |
| Cyprus, Slovakia, Romania, Poland, Portugal | Information pages, no job search |
