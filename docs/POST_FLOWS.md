# Getting LinkedIn hiring posts: the flows

Everything lands in one place, the sheet tab **`post_inbox`**. A reader (`post_inbox.py`, every 2 hours, or on demand) opens each post, checks it is a live opening for a role you
would apply to (Product Manager / Senior PM level, India or a named place), and adds **only those** to `Sheet1` and the history tabs (`posts_history`, `post_jobs`).
The outcome is written back on the inbox row: `added`, `skipped` (with the reason) or `unreadable`.

| Flow | Effort | Volume | Notes |
|---|---|---|---|
| **Share a link to the Telegram bot** | 5 seconds, from your phone | whatever you find | The bot adds it to the inbox and starts the reader right away. |
| **Paste links in the `post_inbox` tab** | 10 seconds, also from the Sheets app | whatever you find | Column A = link. Optional column B = the post text (helps when LinkedIn will not open the post). |
| **`tools/li_posts_local.py` on your computer** | one command, a few times a week | ~30-40 posts per run | Uses YOUR logged-in browser; see the warning in the file. Import the CSV into `post_inbox`. |
| **Google Alerts RSS** | 5 minutes once | a handful a day | Put the alert feed links in the `RSS_FEED_URLS` secret. Safe, no account risk. |
| Keyless search (Yahoo/Brave) | automatic | 0-10 a day, unreliable | Already running inside the daily search. |

Emails: the reader only adds rows. To also queue first emails for posts that carry an address, set the repository variable `POST_INBOX_EMAILS` to `yes`.
