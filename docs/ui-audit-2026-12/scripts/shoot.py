"""Screenshot + measure CarRec screens for the UI/UX audit. Local app only; /explain success is MOCKED (no Gemini call)."""
import json, sys, time, urllib.parse
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5077"
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
METRICS = {}
VIEWS = {"desktop": {"width": 1280, "height": 800}, "mobile": {"width": 375, "height": 812}}
Q = "7 seater diesel SUV under 20 lakh with sunroof and good safety"
Q_RELAX = "electric 7 seater under 6 lakh with ventilated seats"
Q_VAGUE = "good car"

MEASURE = r"""
() => {
  const vw = document.documentElement.clientWidth;
  const out = {overflowX: document.documentElement.scrollWidth > vw, scrollWidth: document.documentElement.scrollWidth, vw};
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const name = el => (el.getAttribute('aria-label') || el.textContent || el.getAttribute('title') || el.getAttribute('placeholder') || '').trim().replace(/\s+/g,' ').slice(0,50);
  out.smallTargets = [...document.querySelectorAll('a,button,input,select,textarea,[role=button],summary')].filter(vis)
    .map(el => { const r = el.getBoundingClientRect(); return {tag: el.tagName.toLowerCase(), name: name(el), w: Math.round(r.width), h: Math.round(r.height)}; })
    .filter(t => (t.w < 24 || t.h < 24) || (vw < 500 && (t.w < 44 || t.h < 44)));
  out.unlabelledInputs = [...document.querySelectorAll('input,textarea,select')].filter(vis).filter(el => {
    const id = el.id; return !(el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || (id && document.querySelector(`label[for="${id}"]`)) || el.closest('label'));
  }).map(el => el.outerHTML.slice(0,120));
  out.imgsNoAlt = [...document.images].filter(i => !i.hasAttribute('alt')).map(i => i.src.slice(-60));
  out.headings = [...document.querySelectorAll('h1,h2,h3,h4')].filter(vis).map(h => h.tagName + ': ' + h.textContent.trim().replace(/\s+/g,' ').slice(0,60)).slice(0,25);
  out.landmarks = {main: document.querySelectorAll('main').length, nav: document.querySelectorAll('nav').length, h1: document.querySelectorAll('h1').length};
  // contrast of every visible text node's parent (sampled)
  const parse = c => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return {r:p[0],g:p[1],b:p[2],a: p.length>3? p[3]:1}; };
  const lum = c => { const f = v => { v/=255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4); }; return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b); };
  const bgOf = el => { while (el) { const c = parse(getComputedStyle(el).backgroundColor); if (c && c.a > 0.5) return c; el = el.parentElement; } return {r:255,g:255,b:255,a:1}; };
  const lows = []; const seen = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const t = walker.currentNode; if (!t.textContent.trim()) continue; const el = t.parentElement; if (!el || !vis(el)) continue;
    if (el.closest('[aria-hidden=true],.sr-only')) continue;
    const s = getComputedStyle(el); const fg = parse(s.color); if (!fg) continue; const bg = bgOf(el);
    const L1 = lum(fg), L2 = lum(bg); const ratio = (Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
    const size = parseFloat(s.fontSize), bold = parseInt(s.fontWeight) >= 700; const large = size >= 24 || (bold && size >= 18.66);
    const need = large ? 3 : 4.5;
    const key = el.className + '|' + s.color;
    if (ratio < need && !seen.has(key)) { seen.add(key); lows.push({text: t.textContent.trim().slice(0,40), cls: String(el.className).slice(0,40), ratio: +ratio.toFixed(2), size}); }
  }
  out.lowContrast = lows.slice(0, 15);
  out.fontSizes = [...new Set([...document.querySelectorAll('body *')].filter(e => e.childNodes.length && [...e.childNodes].some(n => n.nodeType===3 && n.textContent.trim()) && vis(e)).map(e => getComputedStyle(e).fontSize))].sort((a,b)=>parseFloat(a)-parseFloat(b));
  return out;
}
"""


def mock_explain(route):
    body = json.loads(route.request.post_data or "{}")
    ids = body.get("ids", [])[:3]
    ex = {}
    for vid in ids:
        ex[str(vid)] = {
            "sentences": [
                {"text": "It seats seven and runs on diesel, as you asked.", "cites": ["f1", "f2"]},
                {"text": "Reviewers rate its safety highly, and it carries a 5-star Bharat NCAP adult rating.", "cites": ["f3"]},
                {"text": "The panoramic sunroof is standard on this trim.", "cites": ["f4"]},
            ],
            "facts": {
                "f1": {"label": "Seats: 7", "source": "OEM brochure", "source_url": "https://example.com/brochure.pdf", "date": "2026-10-01"},
                "f2": {"label": "Fuel: diesel", "source": "OEM brochure", "source_url": "https://example.com/brochure.pdf", "date": "2026-10-01"},
                "f3": {"label": "Bharat NCAP adult: 5 stars", "source": "Bharat NCAP", "source_url": "https://example.com/bncap", "date": "2025-06-01"},
                "f4": {"label": "Sunroof: panoramic", "source": "OEM brochure", "date": "2026-10-01"},
            },
        }
    route.fulfill(status=200, content_type="application/json", body=json.dumps({"rag": {"status": "ok"}, "explanations": ex}))


def shot(page, name, full=False):
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)


def measure(page, name):
    try:
        METRICS[name] = page.evaluate(MEASURE)
    except Exception as e:
        METRICS[name] = {"error": str(e)}


def run(pw):
    browser = pw.chromium.launch(channel="chrome", headless=True)
    for view, vp in VIEWS.items():
        for theme in ("light", "dark"):
            ctx = browser.new_context(viewport=vp, color_scheme=theme, device_scale_factor=1,
                                      is_mobile=(view == "mobile"), has_touch=(view == "mobile"))
            tag = f"{view}-{theme}"
            p = ctx.new_page()
            # home
            p.goto(BASE + "/", wait_until="networkidle"); time.sleep(0.5)
            shot(p, f"01-home-{tag}"); measure(p, f"home-{tag}")
            if theme == "light":
                shot(p, f"01-home-{tag}-full", full=True)
            # empty search page
            p.goto(BASE + "/recommend", wait_until="networkidle"); time.sleep(0.4)
            shot(p, f"02-search-empty-{tag}"); measure(p, f"search-empty-{tag}")
            # results, explanations mocked OK
            p.route("**/explain", mock_explain)
            p.goto(BASE + "/recommend?q=" + urllib.parse.quote(Q)); p.wait_for_selector("article.car", timeout=60000)
            p.wait_for_selector(".why-rag", timeout=15000); time.sleep(0.6)
            shot(p, f"03-results-cited-{tag}"); measure(p, f"results-cited-{tag}")
            if view == "desktop" and theme == "light":
                shot(p, f"03-results-cited-{tag}-full", full=True)
                # expand first card's sources
                btn = p.query_selector("article.car [data-reviews-toggle]")
                if btn:
                    btn.click(); time.sleep(0.5)
                    p.query_selector("article.car").screenshot(path=str(OUT / f"03b-card-expanded-{tag}.png"))
            if view == "mobile" and theme == "light":
                shot(p, f"03-results-cited-{tag}-full", full=True)
            p.unroute("**/explain")
            # results, real fallback (no key on the local server)
            p.goto(BASE + "/recommend?q=" + urllib.parse.quote(Q + " ")); p.wait_for_selector("article.car", timeout=60000)
            try:
                p.wait_for_function("() => { const s = document.querySelector('.rag-status'); return !s || !s.textContent.includes('Writing'); }", timeout=40000)
            except Exception:
                pass
            time.sleep(0.4)
            shot(p, f"04-results-fallback-{tag}"); measure(p, f"results-fallback-{tag}")
            if theme == "light":
                # relaxed / no exact match
                p.goto(BASE + "/recommend?q=" + urllib.parse.quote(Q_RELAX)); p.wait_for_selector("article.car, .state", timeout=60000); time.sleep(1.5)
                shot(p, f"05-relaxed-{tag}")
                # vague
                p.goto(BASE + "/recommend?q=" + urllib.parse.quote(Q_VAGUE)); p.wait_for_selector("article.car, .state, .refine, .results", timeout=60000); time.sleep(1.5)
                shot(p, f"06-vague-{tag}")
                # nonsense
                p.goto(BASE + "/recommend?q=" + urllib.parse.quote("asdfgh qwerty")); time.sleep(4)
                shot(p, f"07-nonsense-{tag}")
            ctx.close()
            # loading / cold start / error: fresh context per scenario
            ctx = browser.new_context(viewport=vp, color_scheme=theme, is_mobile=(view == "mobile"), has_touch=(view == "mobile"))
            p = ctx.new_page()
            def slow(route):
                time.sleep(14); route.continue_()
            if theme == "light" or view == "desktop":
                p.route("**/predict", slow)
                p.goto(BASE + "/recommend?q=" + urllib.parse.quote(Q + "  "))
                time.sleep(1.0); shot(p, f"08-loading-1s-{tag}")
                time.sleep(7.0); shot(p, f"08-loading-8s-{tag}")
                time.sleep(4.5); shot(p, f"08-loading-12s-{tag}")
                p.unroute("**/predict")
                ctx.close()
                ctx = browser.new_context(viewport=vp, color_scheme=theme, is_mobile=(view == "mobile"), has_touch=(view == "mobile"))
                p = ctx.new_page()
                p.route("**/predict", lambda r: r.fulfill(status=503, body="Service Unavailable"))
                p.goto(BASE + "/recommend?q=" + urllib.parse.quote("hatchback under 8 lakh")); time.sleep(5)
                shot(p, f"09-error-503-{tag}"); measure(p, f"error-{tag}")
                p.unroute("**/predict")
                p.route("**/predict", lambda r: r.abort())
                p.goto(BASE + "/recommend?q=" + urllib.parse.quote("hatchback under 9 lakh")); time.sleep(4)
                shot(p, f"09-error-offline-{tag}")
            # stats
            p.goto(BASE + "/stats", wait_until="networkidle"); time.sleep(0.3)
            shot(p, f"10-stats-{tag}", full=True); measure(p, f"stats-{tag}")
            ctx.close()
    # keyboard focus check on home + results (desktop light)
    ctx = browser.new_context(viewport=VIEWS["desktop"]); p = ctx.new_page()
    p.route("**/explain", mock_explain)
    p.goto(BASE + "/recommend?q=" + urllib.parse.quote(Q)); p.wait_for_selector(".why-rag", timeout=60000); time.sleep(0.5)
    focus = []
    for i in range(18):
        p.keyboard.press("Tab")
        focus.append(p.evaluate("""() => { const e = document.activeElement; const s = getComputedStyle(e);
          return {tag: e.tagName, text: (e.getAttribute('aria-label')||e.textContent||'').trim().replace(/\\s+/g,' ').slice(0,40),
                  outline: s.outlineStyle + ' ' + s.outlineWidth + ' ' + s.outlineColor, shadow: s.boxShadow.slice(0,40)}; }"""))
        if i == 8:
            shot(p, "11-keyboard-focus-desktop-light")
    METRICS["tab-order-results"] = focus
    ctx.close()
    # reduced motion
    browser.close()


with sync_playwright() as pw:
    run(pw)
(OUT / "metrics.json").write_text(json.dumps(METRICS, indent=1))
print("done", len(list(OUT.glob('*.png'))), "png")
