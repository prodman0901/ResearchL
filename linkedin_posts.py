"""Rebuild the linkedin_posts tab (every LinkedIn post, live status)."""
import tracker, posts_today
posts_today.build_all(tracker.open_sheet().spreadsheet)
