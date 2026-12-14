"""The browser the end-to-end tests drive."""
import glob
from pathlib import Path


def chromium():
    """Playwright's headless shell, else GMS_BROWSER, else a Chromium-family browser installed on a Mac."""
    import os
    found = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")))
    if found:
        return found[-1]
    for exe in (os.environ.get("GMS_BROWSER", ""), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser", "/Applications/Chromium.app/Contents/MacOS/Chromium"):
        if exe and Path(exe).is_file():
            return exe
    return None
