import time, urllib.parse
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:5077"; OUT="shots"
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=True)
    for view, vp, theme in [("desktop",{"width":1280,"height":800},"light"),("mobile",{"width":375,"height":812},"light"),("mobile",{"width":375,"height":812},"dark")]:
        c = b.new_context(viewport=vp, color_scheme=theme, is_mobile=view=="mobile", has_touch=view=="mobile"); p = c.new_page()
        held = []
        p.route("**/predict", lambda r: held.append(r))
        p.goto(BASE + "/recommend?q=" + urllib.parse.quote("family SUV under 15 lakh"))
        t0 = time.time()
        for s in ([1, 3, 7, 20, 45] if view=="desktop" and theme=="light" else [1, 7]):
            p.wait_for_timeout(max(0, (s - (time.time()-t0))*1000))
            p.screenshot(path=f"{OUT}/08-loading-{s}s-{view}-{theme}.png")
        if view=="desktop":
            st = p.evaluate("() => ({status: (document.getElementById('search-status')||{}).textContent, btn: document.querySelector('form button[type=submit], .search-btn, button')?.outerHTML.slice(0,200)})")
            print(st)
        for r in held: r.abort()
        c.close()
    b.close()
