"""apply_licensing(page_or_context): inject licensing.css so photos and review text never reach a screenshot or video."""
import os

CSS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "licensing.css")
_ID = "carrec-licensing-css"


def css_text():
    with open(CSS_PATH, encoding="utf-8") as f:
        return f.read()


def _init_script(css):
    # runs before the page's own scripts on every navigation; at that moment <html> may not exist yet, so the style tag is put
    # in as soon as it does, and put back if the app rebuilds the DOM
    return """(() => {
      const css = %r, id = %r;
      const put = () => {
        if (document.getElementById(id) || !document.documentElement) return;
        const s = document.createElement('style'); s.id = id; s.textContent = css;
        (document.head || document.documentElement).appendChild(s);
      };
      put();
      new MutationObserver(put).observe(document, { childList: true, subtree: true });
      document.addEventListener('DOMContentLoaded', put);
    })();""" % (css, _ID)


def apply_licensing(target):
    """target: a Playwright Page or BrowserContext. On a context it covers every later navigation (use this
    for videos); on a page it also injects right now (for the page that is already loaded)."""
    css = css_text()
    ctx = getattr(target, "context", None)
    if ctx is None or callable(ctx):
        # BrowserContext (has no .context attribute)
        target.add_init_script(_init_script(css))
        return
    # Page: init script for later navigations + immediate injection into the current document
    target.add_init_script(_init_script(css))
    target.evaluate(_init_script(css))
