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
1. Run with DRY_RUN="true" (default) for a few days; review the sent_log tab (body column).
2. Set DRY_RUN to "false" in .github/workflows/daily.yml.
