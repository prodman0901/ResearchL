"""Telegram exception channel: only jobs that need a human (captcha, Cloudflare, unsupported verification, repeated failure).
Needs two repository secrets, set by you in GitHub: TELEGRAM_BOT_TOKEN (from @BotFather) and TELEGRAM_CHAT_ID. Without them this is a no-op."""
import os


def enabled():
    return bool(os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"))


def send(text):
    if not enabled():
        print("[telegram not configured] would send:", text[:120].replace("\n", " | "))
        return False
    import requests
    try:
        r = requests.post(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage",
                          json={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text[:4000], "disable_web_page_preview": True}, timeout=20)
        return r.ok
    except Exception as e:
        print("[telegram error]", str(e)[:100])
        return False


def blocked_digest(items, title="Needs you"):
    """items: (company, role, link, reason). One message per ~12 jobs so a big run doesn't flood the chat."""
    if not items:
        return
    for i in range(0, len(items), 12):
        lines = [f"{title} ({i + 1}-{min(i + 12, len(items))} of {len(items)}):"]
        for comp, role, link, why in items[i:i + 12]:
            lines.append(f"\n• {comp} - {role[:60]}\n  {why[:90]}\n  {link}")
        send("\n".join(lines))
