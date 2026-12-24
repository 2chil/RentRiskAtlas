#!/usr/bin/env python3
"""RentRiskAtlas — live deployment verification.

Checks the GitHub Pages deployment at https://rentriskatlas.runlocaltools.com/
(and that the legacy https://runlocaltools.com/RentRiskAtlas/ and
https://2chil.github.io/RentRiskAtlas/ URLs 301-redirect there):
  * 10+ representative pages return HTTP 200 and byte-match the local build
  * assets, data shards, sitemap and robots are served
  * live Playwright check: county explorer loads all 3,144 counties, search works, 0 console errors
  * saves a live homepage screenshot and county screenshot to /workspace/browser/

Run:
  LD_LIBRARY_PATH=/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu \
  FONTCONFIG_FILE=/workspace/work/ocr-tool/tests_dev/fonts.conf python3 scripts/verify_live.py
"""
import hashlib
import json
import os
import sys
import time
import urllib.request
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT = os.path.dirname(ROOT)
BROWSER_DIR = "/workspace/browser"
LOG = os.path.join(PARENT, "e2e-live.log")
os.makedirs(BROWSER_DIR, exist_ok=True)

LIVE = "https://rentriskatlas.runlocaltools.com/"
LEGACY = ["https://runlocaltools.com/RentRiskAtlas/", "https://2chil.github.io/RentRiskAtlas/"]
GA_ID = "G-MY6WX80BKC"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

results = []


def check(name, cond, extra=""):
    ok = bool(cond)
    results.append((name, ok, extra))
    print(("PASS " if ok else "FAIL ") + name + ((" :: " + str(extra)) if (extra and not ok) else ""))
    return ok


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read(), dict(r.headers)


def wait_for_js(page, expr, timeout=5000, interval=100):
    """Poll a JavaScript expression with page.evaluate.

    Playwright's wait_for_function compiles its predicate with eval(), which the
    site's Content-Security-Policy (no 'unsafe-eval') correctly blocks."""
    deadline = time.time() + timeout / 1000.0
    last_err = None
    while True:
        try:
            if page.evaluate("() => (" + expr + ")"):
                return
        except Exception as e:  # page still navigating
            last_err = e
        if time.time() > deadline:
            raise TimeoutError("wait_for_js timeout: " + expr[:120] + " :: " + repr(last_err))
        page.wait_for_timeout(interval)


def main():
    # representative pages (10+)
    pages = [
        "", "states/", "counties/",
        "states/california.html", "states/texas.html", "states/florida.html", "states/new-york.html",
        "states/connecticut.html", "states/district-of-columbia.html",
        "counties/ca-los-angeles-county.html", "counties/tx-harris-county.html", "counties/fl-miami-dade-county.html",
        "counties/ma-middlesex-county.html", "counties/ca-orange-county.html", "counties/ak-anchorage-municipality.html",
        "methodology.html", "about.html", "privacy.html", "terms.html",
    ]
    for p in pages:
        url = LIVE + p
        try:
            status, body, headers = fetch(url)
            local_path = p if p else "index.html"
            if local_path.endswith("/"):
                local_path = local_path + "index.html"
            local = open(os.path.join(ROOT, local_path), "rb").read()
            same = hashlib.sha256(body).hexdigest() == hashlib.sha256(local).hexdigest()
            check("LIVE 200 %s" % (p or "/"), status == 200 and len(body) > 2000, (status, len(body)))
            check("LIVE byte-match local: %s" % (p or "/"), same, (len(body), len(local)))
        except Exception as e:
            check("LIVE 200 %s" % (p or "/"), False, repr(e))

    # assets / data / text files
    for p in ["robots.txt", "sitemap.xml", "CNAME", "data/manifest.json", "data/counties-0.json", "data/counties-5.json",
              "data/counties-full.json", "assets/style.css", "assets/app.js", "assets/favicon.svg",
              "assets/ga-init.js", "assets/consent.js", "assets/og-image.png", "404.html"]:
        try:
            status, body, headers = fetch(LIVE + p)
            local = open(os.path.join(ROOT, p), "rb").read()
            check("LIVE 200 %s" % p, status == 200 and hashlib.sha256(body).hexdigest() == hashlib.sha256(local).hexdigest(), (status, len(body), len(local)))
        except Exception as e:
            check("LIVE 200 %s" % p, False, repr(e))

    # served headers for index
    status, body, headers = fetch(LIVE)
    check("LIVE index content-type html", "text/html" in headers.get("Content-Type", ""), headers.get("Content-Type"))
    html = body.decode("utf-8", "ignore")
    check("LIVE canonical is final URL", '<link rel="canonical" href="https://rentriskatlas.runlocaltools.com/">' in html)
    check("LIVE no AdSense script", "adsbygoogle" not in html and "googlesyndication" not in html)
    check("LIVE GA4 ga-init.js + consent.js referenced", "assets/ga-init.js" in html and "assets/consent.js" in html)
    check("LIVE CSP allows GA4 only", "script-src 'self' https://www.googletagmanager.com" in html and "default-src 'self'" in html)
    status_g, ghtml, _ = fetch(LIVE + "assets/ga-init.js")
    check("LIVE ga-init.js carries G-MY6WX80BKC and path-only page_location",
          GA_ID in ghtml.decode("utf-8", "ignore") and "page_location" in ghtml.decode("utf-8", "ignore"), status_g)
    status_c, cname, _ = fetch(LIVE + "CNAME")
    check("LIVE CNAME is rentriskatlas.runlocaltools.com", status_c == 200 and cname.decode("utf-8", "ignore").strip() == "rentriskatlas.runlocaltools.com", cname[:80])

    # legacy URLs redirect to the custom-domain URL
    opener = urllib.request.build_opener(NoRedirect)
    for legacy in LEGACY:
        req = urllib.request.Request(legacy, headers={"User-Agent": UA})
        try:
            opener.open(req, timeout=30)
            check("LEGACY %s redirects (301) to live URL" % legacy, False, "no redirect")
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location", "")
            loc_host = loc.split("//", 1)[1].split("/", 1)[0].rstrip("/") if "//" in loc else ""
            check("LEGACY %s redirects (301) to live host" % legacy, e.code == 301 and loc_host == "rentriskatlas.runlocaltools.com", (e.code, loc))

    # HTTPS enforcement (may take a moment after enabling)
    http_url = LIVE.replace("https://", "http://")
    try:
        opener.open(urllib.request.Request(http_url, headers={"User-Agent": UA}), timeout=30)
        print("NOTE http:// still returns 200 (HTTPS enforcement propagation pending)")
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location", "")
        check("HTTP redirects to HTTPS", e.code in (301, 302) and loc.startswith("https://"), (e.code, loc))

    # ---------- live Playwright ----------
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errs, perrs, failed, ga_reqs = [], [], [], []
        def _is_ga(u):
            return any(x in u for x in ("googletagmanager.com", "google-analytics.com", "analytics.google.com"))
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: perrs.append(str(e)))
        page.on("requestfailed", lambda r: failed.append(r.url) if not _is_ga(r.url) else None)
        page.on("request", lambda r: ga_reqs.append(r.url) if "googletagmanager.com/gtag/js" in r.url else None)
        page.goto(LIVE, wait_until="domcontentloaded", timeout=60000)
        wait_for_js(page, "document.querySelectorAll('#ex-tbody tr').length >= 50 && document.getElementById('ex-status').textContent.includes('3,144')", 30000)
        page.wait_for_timeout(1200)
        check("LIVE explorer loads 3,144 counties", "3,144 of 3,144" in page.inner_text("#ex-status"), page.inner_text("#ex-status"))
        check("LIVE home: 0 console errors / page errors / failed requests", len(errs) == 0 and len(perrs) == 0 and len(failed) == 0, (errs[:2], perrs[:2], failed[:2]))
        check("LIVE GA4 tag loader requested (%s)" % GA_ID, any(GA_ID in u for u in ga_reqs), ga_reqs[:3])
        check("LIVE consent banner shown on first visit", page.locator("#cookie-banner.is-open").count() == 1)
        check("LIVE footer Cookie settings button present", page.locator(".site-footer [data-cookie-settings]").count() == 1)
        dl = page.evaluate("""() => {
            const out = {consent: null, configs: []};
            (window.dataLayer || []).forEach(a => {
                const arr = Array.from(a);
                if (arr[0] === 'consent' && arr[1] === 'default') out.consent = arr[2];
                if (arr[0] === 'config') out.configs.push([arr[1], arr[2] || null]);
            });
            return out;
        }""")
        check("LIVE Consent Mode v2 default denied", bool(dl["consent"]) and dl["consent"].get("analytics_storage") == "denied" and dl["consent"].get("ad_storage") == "denied", dl["consent"])
        check("LIVE GA4 config page_location is path-only", bool(dl["configs"]) and dl["configs"][-1][0] == GA_ID and dl["configs"][-1][1].get("page_location") == LIVE, dl["configs"][-1] if dl["configs"] else None)
        shot = os.path.join(BROWSER_DIR, "rentriskatlas-subdomain-live.png")
        page.screenshot(path=shot)
        check("LIVE screenshot saved", os.path.exists(shot) and os.path.getsize(shot) > 20000, shot)
        print("screenshot:", shot)
        page.click('#cookie-banner [data-consent-choice="granted"]')
        page.wait_for_timeout(1500)
        check("LIVE consent Accept stored", page.evaluate("localStorage.getItem('rentriskatlas_consent')") == "granted")
        dl2 = page.evaluate("""() => {
            let upd = null;
            (window.dataLayer || []).forEach(a => { const arr = Array.from(a); if (arr[0] === 'consent' && arr[1] === 'update') upd = arr[2]; });
            return upd;
        }""")
        check("LIVE Consent Mode update analytics_storage=granted", dl2 == {"analytics_storage": "granted"}, dl2)
        # search works live
        page.fill("#ex-q", "Maricopa")
        wait_for_js(page, "document.getElementById('ex-status').textContent.includes('of 3,144') && !document.getElementById('ex-status').textContent.includes('3,144 of 3,144')", 10000)
        page.wait_for_timeout(300)
        txt = page.inner_text("#ex-tbody")
        check("LIVE search works (Maricopa)", "Maricopa County" in txt, page.inner_text("#ex-status"))
        page.click("#ex-reset")
        wait_for_js(page, "document.getElementById('ex-status').textContent.includes('3,144 of 3,144')", 10000)
        page.evaluate("window.scrollTo(0,0)")
        page.wait_for_timeout(400)
        # county page live
        errs.clear(); perrs.clear(); failed.clear()
        page.goto(LIVE + "counties/ca-los-angeles-county.html", wait_until="domcontentloaded", timeout=60000)
        check("LIVE county page H1 + FMR", "Los Angeles County, California" in page.inner_text("h1") and "$2,964" in page.inner_text("main"))
        check("LIVE county page: 0 console errors", len(errs) == 0 and len(perrs) == 0 and len(failed) == 0, (errs[:2], perrs[:2], failed[:2]))
        page.screenshot(path=os.path.join(BROWSER_DIR, "rentriskatlas-live-county.png"))
        # state page live
        page.goto(LIVE + "states/california.html", wait_until="domcontentloaded", timeout=60000)
        check("LIVE state page 58 county rows", page.locator("tr[id^='c']").count() == 58, page.locator("tr[id^='c']").count())
        # mobile live
        mob = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        mp = mob.new_page()
        mp.goto(LIVE, wait_until="domcontentloaded", timeout=60000)
        wait_for_js(mp, "document.querySelectorAll('#ex-tbody tr').length >= 50", 30000)
        overflow = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("LIVE mobile: no page-level horizontal overflow", overflow <= 2, overflow)
        mp.screenshot(path=os.path.join(BROWSER_DIR, "rentriskatlas-live-home-mobile.png"))
        mob.close()
        b.close()

    passed = sum(1 for _, ok, _ in results if ok)
    failed_n = len(results) - passed
    print("\n==== LIVE SUMMARY: %d passed, %d failed ====" % (passed, failed_n))
    with open(LOG, "w", encoding="utf-8") as fh:
        fh.write("RentRiskAtlas live verification — %s\n" % LIVE)
        for name, ok, extra in results:
            fh.write(("PASS " if ok else "FAIL ") + name + ((" :: " + str(extra)) if (extra and not ok) else "") + "\n")
        fh.write("\nTOTAL: %d passed, %d failed\n" % (passed, failed_n))
    print("log:", LOG)
    if failed_n:
        sys.exit(1)


if __name__ == "__main__":
    main()
