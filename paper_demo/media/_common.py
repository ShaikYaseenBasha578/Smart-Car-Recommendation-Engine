"""Shared helpers for the demo media scripts: browser launch, context factory, light theme, warm-up."""
import glob
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

DEFAULT_BASE = "http://127.0.0.1:5207"


def chromium_path():
    """CARREC_CHROMIUM if set, else the newest chrome-headless-shell cached by Playwright (never downloads anything)."""
    env = os.environ.get("CARREC_CHROMIUM")
    if env:
        return env
    cache = os.path.expanduser("~/Library/Caches/ms-playwright")
    found = sorted(glob.glob(os.path.join(cache, "chromium_headless_shell-*", "chrome-headless-shell-*", "chrome-headless-shell")))
    if found:
        return found[-1]
    found = sorted(glob.glob(os.path.join(cache, "chromium-*", "chrome-*", "Google Chrome for Testing.app", "Contents", "MacOS", "Google Chrome for Testing")))
    return found[-1] if found else None


def launch(p):
    return p.chromium.launch(executable_path=chromium_path())


# applied before any page script: pin the app's own theme setting to light (templates/_theme_head.html reads it)
LIGHT_INIT = "try { localStorage.setItem('carrec-theme', 'light'); } catch (e) {}"


def new_context(browser, width=1440, height=900, scale=2, **kw):
    ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=scale,
                              color_scheme="light", reduced_motion="no-preference", locale="en-IN", **kw)
    ctx.add_init_script(LIGHT_INIT)
    ctx.set_default_timeout(60000)
    return ctx


def warm(base, limit=180):
    """GET / until it answers 200 (a sleeping Render instance can take minutes). Returns seconds waited."""
    t0 = time.time()
    while True:
        try:
            with urllib.request.urlopen(base.rstrip("/") + "/", timeout=30) as r:
                if r.status == 200:
                    return time.time() - t0
        except Exception:
            pass
        if time.time() - t0 > limit:
            raise SystemExit(f"site did not answer 200 within {limit}s: {base}")
        time.sleep(3)
