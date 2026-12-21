"""Every script in this repo opens the sheet with gspread.authorize. Many workflows run at once and share Google's per-minute read quota; without back-off a 429
fails the whole run (and GitHub emails a failure notice). This makes back-off-and-retry the default for every caller (python loads this file automatically)."""
try:
    import gspread
    _orig = gspread.authorize

    def authorize(credentials, *args, **kw):
        if not args:
            kw.setdefault("http_client", gspread.BackOffHTTPClient)
        return _orig(credentials, *args, **kw)
    gspread.authorize = authorize
except Exception:
    pass
