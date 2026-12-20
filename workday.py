"""No email on weekends. Searching, finding and queueing carry on every day; only SENDING (first emails, follow-ups, check-ins, auto-replies) waits for Monday.
Weekend = Saturday and Sunday in IST. NO_WEEKEND_SEND=false switches the rule off; WEEKEND_DAYS (default '5,6', Monday=0) changes the days."""
import os
from datetime import datetime, timedelta, timezone


def ist_now(now=None):
    return (now or datetime.now(timezone.utc)) + timedelta(hours=5, minutes=30)


def is_weekend(now=None):
    if (os.getenv("NO_WEEKEND_SEND") or "true").lower() != "true":
        return False
    days = {int(x) for x in os.getenv("WEEKEND_DAYS", "5,6").split(",") if x.strip().isdigit()}
    return ist_now(now).weekday() in days
