# Setup values (GitHub repo -> Settings -> Secrets and variables -> Actions)

## Variables (not secret)
MY_NAME          = Yatharth Jain
TARGET_ROLE      = Product Manager
EXPERIENCE_LINE  = 3+ years of product management experience owning P&L, roadmap and revenue growth for AI and marketplace products. At Lokal I took a 0-to-1 marketplace to Rs 5.4 Cr/month revenue.
MY_PHONE         = +91 8951278334
MY_LINKEDIN      = https://in.linkedin.com/in/yatharth-jain-

## Secrets
APIFY_TOKEN, GOOGLE_SHEET_ID, GOOGLE_SERVICE_ACCOUNT_JSON,
OPENAI_API_KEY, SMTP_USER (Gmail address to send from), SMTP_APP_PASSWORD

## Order
1. Emails now send automatically with resume.pdf attached (DRY_RUN="false" in .github/workflows/daily.yml). Review the sent_log tab afterwards.
2. To pause sending and only draft, set DRY_RUN to "true".

## Quality filter and your experience bank
- **Quality score** (`tracker.py`, `quality()`): each post gets 0-100 and only posts >= `QUALITY_MIN` (default 20) reach the sheet, best first.
  Points for first-person hiring ("we're hiring", "I'm hiring"), role in the headline, location, experience/level, a clear apply route.
  Penalties for digests/roundups, many links or emails, numbered job lists, engagement bait, job-bot templates, very thin posts.
  The `quality`, `role_type` (PM, Senior/Lead PM, Strategy, Investment, AI, Digital Transformation) and `why_quality` columns show the reasoning.
  Set repo variable `QUALITY_MIN` to tune (higher = stricter).
- **Experience bank** (`profile.md`): every employer/project with "Relevant for" tags. For each post the email writer picks the matching entries
  and tailors the "Why me" bullets. Add new roles there; only numbers present in that file can appear in an email.
- **Status column** (last column of the main sheet): every post shows where it stands. Emailed posts update automatically every run:
  `Emailed <date>` -> `Follow-up 1 sent` -> `Follow-up 2 sent (done)`, or `Replied`, `Skipped: <reason>`, `Send failed`.
  Posts with no email start as `To do: apply via link` / `DM author on LinkedIn` / `call/WhatsApp`; edit those by hand (e.g. `Applied`) and the script will not overwrite them.
- **Daily cost and volume** (`daily_log` tab, one row per run): keywords run, posts fetched, roles kept, new roles added, emails sent, follow-ups, skipped, Apify cost, OpenAI cost (estimated from tokens at gpt-4o-mini prices; set `OPENAI_IN_PER_M` / `OPENAI_OUT_PER_M` if you change model), total in USD and approx INR (`USD_INR`, default 88).
- **Never applied to:** intern/trainee/fresher/APM roles, engineering roles (engineer, developer, SDE, DevOps, QA, architect, data scientist, full-stack...) and pharma. A post whose headline names a Product Manager role is kept even if it mentions engineers.

## More sources (jobs, career pages)
- **Job boards** (`sources.py`, via Apify): LinkedIn Jobs, Naukri, Indeed, iimjobs, Instahyre. Titles searched are in `job_titles.txt`; each runs India-wide and Remote, last 24h.
  Same filters as posts (roles.py): no engineering/junior/pharma. The same role on two boards is added once. `source` and `company` columns show where each row came from.
- **Company career pages** (`companies.txt`): Greenhouse / Lever / Ashby boards by name, or a plain careers URL. Only India/remote roles are kept. Add companies there.
- **X/Twitter** (`x_queries.txt`): off by default (`ENABLE_X`), the Apify actor is capped on the free plan.
- **Cost knobs:** `JOB_LIMIT` (results per board per search, default 25), `ENABLE_JOBS=false` to turn all of this off. Check the `daily_log` tab.
- **Paced sending (keeps mail out of spam):** emails go out in batches of 20 (`BATCH_SIZE`), 6-14 s apart at random (`SEND_DELAY_MIN_SECS` / `SEND_DELAY_MAX_SECS`), with a 90 s rest and a fresh Gmail connection between batches (`BATCH_PAUSE_SECS`). `sent_log` is saved after every batch, so a stopped run never re-sends. 100 emails take about 20 minutes.

## Spam-safe sending (24 h spread)
- **Two workflows.** `daily.yml` (8:00 IST) finds roles and only *queues* emails in `sent_log` (status `queued`). `send.yml` runs every hour and sends a few, so a day's mail is spread over 24 hours, with follow-ups going out the same way.
- **Limits** (env vars in `send.yml`): `HOURLY_MAX` 8 per hour; `DAILY_MAX_TOTAL` 100 (first emails + follow-ups in any 24 h); `MAX_PER_DOMAIN_24H` 0 = no per-company limit (set a number to cap one domain per 24 h); random 30-120 s gaps; `SEND_WINDOW_IST` (default all day, e.g. `8-21` for office hours only).
- **Warm-up ramp:** day 1 sends at most 30, +10 each day until the daily cap. A brand-new sending pattern is what gets flagged.
- **Bounces and replies:** every hour it reads your inbox for mailer-daemon bounces (marks `bounced`, nothing more is sent to that address) and for replies (marks `replied`, follow-ups stop).
- **Content:** unique, plain-text emails with one PDF, no links or images; each says "If this isn't the right fit, just reply and I won't follow up." One email per address ever.
- To send everything during the daily run instead, set `MAIL_MODE: "now"` in `daily.yml`.

## Cost: free libraries first
- **Jobs:** LinkedIn Jobs, Indeed and Naukri are scraped with the free `python-jobspy` library (`JOB_BACKEND=jobspy`). If a board returns nothing 3 searches in a row (blocked or rate-limited) it switches to the paid Apify actor for the rest of the run (`APIFY_FALLBACK`). iimjobs and Instahyre have no free library, so they stay on Apify, capped at 30 and 40 results.
- **Company career pages** are free (public Greenhouse/Lever/Ashby JSON and plain HTML).
- **Still paid:** the LinkedIn *post* search (no free library for it): 23 searches x 20 posts.
- **Probe:** run the manual `probe-sources` workflow to see which free sources work from GitHub's servers and which `companies.txt` boards exist. It costs nothing and touches no sheet.

## Official sources and automatic company discovery
- **Official public APIs:** Greenhouse / Lever / Ashby job boards, Hacker News "Who is hiring" (Algolia API), Remotive and RemoteOK feeds; plus Adzuna (India) and Jooble if you add free keys as repo secrets `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `JOOBLE_KEY` (optional; skipped when missing). LinkedIn, Indeed and Naukri have no public job-search API, so those use the free python-jobspy library.
- **You don't pick companies.** `seed_companies.txt` holds ~140 company names; each daily run also takes every company seen in that day's jobs. The code finds each one's official Greenhouse/Lever/Ashby board and remembers it in the `boards` tab. Then it checks all known boards for matching roles. Add/delete names in `seed_companies.txt` any time.

## Finding emails for more roles (free)
For every new job that has no email in its listing, the run now tries, in order:
1. **LinkedIn descriptions**: opens the public page of each LinkedIn job (up to `LINKEDIN_DESC_MAX`, default 60/run) and reads "mail your CV to...".
2. **Apply links**: if the apply link is the company's own site or careers page (not a job board), opens it and looks for published hiring addresses.
3. **Company website**: finds the company's site (from the listing, else a verified guess) and reads `/careers`, `/jobs`, `/contact`, `/about` for `careers@`, `jobs@`, `hr@`, `talent@`, `recruitment@` (same domain only).
Results are remembered in the `company_contacts` tab, so each company is looked up once (`COMPANY_LOOKUP_MAX`, default 120/run). Rows filled this way say so in `why_quality`.

## More job portals (Apify, pay per result, on by default with ENABLE_PAID_BOARDS)
Shine (India, recruiter emails), GulfTalent (Gulf states) and Bayt (Middle East / international) join iimjobs and Instahyre.
Each costs well under a cent per job. Bayt needs a paid Apify plan to return descriptions and contacts.
Turn all paid boards off with `ENABLE_PAID_BOARDS=false` in `daily.yml`.

## International portals (portals.py, free)
`countries.txt` lists where to search (tier 1 and 2 every run, tier 3 every other day) and `international_titles.txt` the titles.
- Free, no key: MyCareersFuture (Singapore), Bundesagentur fur Arbeit (Germany), EURES (EU, best effort), WeWorkRemotely.
- Free keys you already may have set: Adzuna covers GB, DE, NL, SG, AT, AU, CA, US, CH, FR, NZ, BE, PL, ES, IT; Jooble covers the rest by country name (Ireland, Finland, Sweden, Denmark, Estonia, Japan, Luxembourg ...).
- Many government portals (Work in Finland, Make it in Germany, Welcome to NL ...) are relocation guides, not job boards, so they have no vacancies to read; their countries are covered through the sources above.
- `ENABLE_INTERNATIONAL=false` switches this off. International roles are kept for any location and are never restricted to India.


---
# Current setup (updated 2026-12-11)

Not searched for any more: consultant roles and founder's / CEO / MD-office (chief of staff) roles (`roles.py` NOT_WANTED_RE, plus the search lists).

## Workflows (all independent, run in parallel; each has its own lock)
| Workflow | When | What |
|---|---|---|
| `daily.yml` | 00:01 IST, retried every 30 min until 06:00 IST | Job search (LinkedIn posts, job boards, company feeds, portals), fills the main tab and `sent_log` queue; then starts `send.yml` |
| `send.yml` | hourly-ish 06:00-24:00 IST, self-chaining | Sends queued job emails and follow-ups (day 1, 3, 7, 14, 30) from all accounts at once |
| `devleads.yml` | collect daily 09:10 IST, send every 2 h | Jobs `posts`, `tenders`, `send` run in parallel. Tab `dev_leads` |
| `alerts.yml` | every 3 h | Reads freelance-platform alert emails, saves jobs with a draft proposal (you submit them) |
| `apply.yml` | manual | Auto-apply to links (dry run unless `live=true`) |
| `contacts.yml` | manual | Apollo export / import |
| `recon.yml` | manual | One-off probes (point it at a `reconNN.py`) |

## Secrets and variables
Job email: `SMTP_USER`, `SMTP_APP_PASSWORD`, `SENDERS` (`a@gmail.com:pass;b@gmail.com:pass`), `OPENAI_API_KEY`, `APIFY_TOKEN`, `GOOGLE_SERVICE_ACCOUNT_JSON`, `GOOGLE_SHEET_ID`.
Dev leads (all optional until you want sending):
- Secret `DEV_SENDERS` = `devmail@gmail.com:apppassword` (the 4th account). Job accounts lend spare quota only when no job email is queued.
- Variables `DEV_SEND=true`, `DEV_NAME`, `DEV_PORTFOLIO` (link), `DEV_COMPANY`, `DEV_PHONE`, `DEV_DAILY_MAX` (default 40), `DEV_JOB_ACCT_CAP` (default 40).
- Alerts: variable `ALERT_USER` and secret `ALERT_PASSWORD` if the alert inbox is not the first `DEV_SENDERS` account.
- `ENABLE_X=true` to include X posts. `EXCLUDE_COMPANIES` (regex) blocks more companies for both job and dev leads.

## Tabs in the sheet
First tab (job tracker), `sent_log` (every email + follow-ups), `dev_leads`, `apollo_contacts`, `apollo_targets`, `apollo_import`, `company_contacts`, run-log tab, `assisted_apply`.

## Role scope
Product, consulting, strategy, investment, MD/CEO office, digital transformation, AI, business; also part-time / freelance / contract / fractional versions. Excluded: pharma, engineering, sales/BD, non-investment analysts, intern/trainee/APM (Associate Product Manager is excluded), your own employers and astro startups.

## Dev leads
Sources: HN, Show HN, Reddit (blocked from the runner), remote boards, funding news, YC, LinkedIn/X posts, stale job posts, partner directories, government tender portals (~210, `tender_portals*.csv`), TED/UK/World Bank tenders, award winners, UK grants. Tenders are saved as `tender: review` unless the notice shows an email (then an expression-of-interest email is queued). Markets are tiered (US, UK, UAE, Singapore, Australia first).
