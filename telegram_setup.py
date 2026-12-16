"""Prints the chat id(s) that have messaged your bot (uses the TELEGRAM_BOT_TOKEN repository secret; the token is never printed)."""
import os, requests
tok = os.environ.get("TELEGRAM_BOT_TOKEN", "")
if not tok:
    raise SystemExit("TELEGRAM_BOT_TOKEN secret is not set")
me = requests.get(f"https://api.telegram.org/bot{tok}/getMe", timeout=20).json()
print("bot:", (me.get("result") or {}).get("username"), "| ok:", me.get("ok"))
wh = requests.get(f"https://api.telegram.org/bot{tok}/getWebhookInfo", timeout=20).json().get("result", {})
print("webhook url set:", bool(wh.get("url")), "| pending updates:", wh.get("pending_update_count"))
r = requests.get(f"https://api.telegram.org/bot{tok}/getUpdates", timeout=20).json()
print("getUpdates ok:", r.get("ok"), "| error:", r.get("description"), "| updates:", len(r.get("result", [])))
up = r.get("result", [])
seen = {}
for u in up:
    m = u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}
    c = m.get("chat") or {}
    if c.get("id"):
        seen[c["id"]] = c.get("username") or c.get("title") or c.get("first_name")
print("CHAT IDS:", seen or "none yet - open your bot in Telegram, press Start, send 'hi', then run this again")
if os.environ.get("TELEGRAM_CHAT_ID"):
    import notify
    print("TEST MESSAGE SENT:", notify.send("✅ ResearchL is connected. You'll only get a message here when a job needs you (captcha, Cloudflare block, failed submit)."))
