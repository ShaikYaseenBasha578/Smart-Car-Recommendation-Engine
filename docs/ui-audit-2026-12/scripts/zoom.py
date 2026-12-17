import urllib.parse
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=True)
    for w in (320, 640):
        c = b.new_context(viewport={"width": w, "height": 800}); p = c.new_page()
        p.route("**/explain", lambda r: r.fulfill(status=200, content_type="application/json", body='{"rag":{"status":"fallback","reason":"x"},"explanations":{}}'))
        p.goto("http://127.0.0.1:5077/recommend?q=" + urllib.parse.quote("family SUV under 15 lakh")); p.wait_for_selector("article.car", timeout=60000); p.wait_for_timeout(800)
        print(w, p.evaluate("() => [document.documentElement.scrollWidth, [...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > document.documentElement.clientWidth + 1).slice(0,5).map(e => e.tagName + '.' + e.className)]"))
        p.screenshot(path=f"shots/12-reflow-{w}px.png")
        c.close()
    b.close()
