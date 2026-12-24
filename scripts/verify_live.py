#!/usr/bin/env python3
"""RentRiskAtlas — live deployment verification.

Checks the GitHub Pages deployment at https://runlocaltools.com/RentRiskAtlas/
(and that the legacy https://2chil.github.io/RentRiskAtlas/ URL redirects there):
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

LIVE = "https://runlocaltools.com/RentRiskAtlas/"
LEGACY = "https://2chil.github.io/RentRiskAtlas/"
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
    for p in ["robots.txt", "sitemap.xml", "data/manifest.json", "data/counties-0.json", "data/counties-5.json",
              "data/counties-full.json", "assets/style.css", "assets/app.js", "assets/favicon.svg",
              "assets/og-image.png", "404.html"]:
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
    check("LIVE canonical is final URL", '<link rel="canonical" href="https://runlocaltools.com/RentRiskAtlas/">' in html)
    check("LIVE no AdSense script", "adsbygoogle" not in html and "googlesyndication" not in html)

    # legacy GitHub Pages URL redirects to the custom-domain URL
    opener = urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(LEGACY, headers={"User-Agent": UA})
    try:
        opener.open(req, timeout=30)
        check("LEGACY url redirects (301) to live URL", False, "no redirect")
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location", "")
        check("LEGACY url redirects (301) to live URL", e.code == 301 and loc.rstrip("/") == LIVE.rstrip("/"), (e.code, loc))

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
        errs, perrs, failed = [], [], []
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: perrs.append(str(e)))
        page.on("requestfailed", lambda r: failed.append(r.url))
        page.goto(LIVE, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("document.querySelectorAll('#ex-tbody tr').length >= 50 && document.getElementById('ex-status').textContent.includes('3,144')", timeout=30000)
        check("LIVE explorer loads 3,144 counties", "3,144 of 3,144" in page.inner_text("#ex-status"), page.inner_text("#ex-status"))
        check("LIVE home: 0 console errors / page errors / failed requests", len(errs) == 0 and len(perrs) == 0 and len(failed) == 0, (errs[:2], perrs[:2], failed[:2]))
        # search works live
        page.fill("#ex-q", "Maricopa")
        page.wait_for_function("document.getElementById('ex-status').textContent.includes('of 3,144') && !document.getElementById('ex-status').textContent.includes('3,144 of 3,144')", timeout=10000)
        page.wait_for_timeout(300)
        txt = page.inner_text("#ex-tbody")
        check("LIVE search works (Maricopa)", "Maricopa County" in txt, page.inner_text("#ex-status"))
        page.click("#ex-reset")
        page.wait_for_function("document.getElementById('ex-status').textContent.includes('3,144 of 3,144')", timeout=10000)
        page.evaluate("window.scrollTo(0,0)")
        page.wait_for_timeout(400)
        shot = os.path.join(BROWSER_DIR, "rentriskatlas-live-home.png")
        page.screenshot(path=shot)
        check("LIVE screenshot saved", os.path.exists(shot) and os.path.getsize(shot) > 20000, shot)
        print("screenshot:", shot)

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
        mp.wait_for_function("document.querySelectorAll('#ex-tbody tr').length >= 50", timeout=30000)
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
