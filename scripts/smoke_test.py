#!/usr/bin/env python3
"""RentRiskAtlas — local Playwright smoke test (desktop + mobile).

Serves the built site with Python's http.server, drives the county explorer and spot-checks
state/county pages, console errors and layout overflow, and saves screenshots.

Run:
  LD_LIBRARY_PATH=/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu \
  FONTCONFIG_FILE=/workspace/work/ocr-tool/tests_dev/fonts.conf python3 scripts/smoke_test.py
"""
import functools
import http.server
import json
import os
import socket
import socketserver
import sys
import threading
import time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT = os.path.dirname(ROOT)
SHOTS = os.path.join(PARENT, "screenshots")
LOG = os.path.join(PARENT, "e2e-local.log")
os.makedirs(SHOTS, exist_ok=True)

results = []


def check(name, cond, extra=""):
    ok = bool(cond)
    results.append((name, ok, extra))
    line = ("PASS " if ok else "FAIL ") + name + ((" :: " + str(extra)) if (extra and not ok) else "")
    print(line)
    return ok


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


GA_STUB = "/* gtag.js stub for the offline local smoke test */ window.dataLayer = window.dataLayer || [];"


def _ga_stub(route):
    route.fulfill(status=200, content_type="application/javascript", body=GA_STUB)


DATALAYER_JS = """() => {
    const out = { consent: null, update: null, config: null, configs: [] };
    (window.dataLayer || []).forEach(a => {
        const arr = Array.from(a);
        if (arr[0] === 'consent' && arr[1] === 'default') out.consent = arr[2];
        if (arr[0] === 'consent' && arr[1] === 'update') out.update = arr[2];
        if (arr[0] === 'config') { out.config = arr[2] || null; out.configs.push([arr[1], arr[2] || null]); }
    });
    return out;
}"""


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
    port = free_port()
    handler = functools.partial(Quiet, directory=ROOT)
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", port), handler)
    httpd.daemon_threads = True
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = "http://127.0.0.1:%d" % port
    print("serving", ROOT, "at", base)

    with open(os.path.join(ROOT, "build", "dataset.json"), encoding="utf-8") as fh:
        site_url = json.load(fh)["meta"]["site_url"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.route("https://www.googletagmanager.com/**", _ga_stub)
        page = ctx.new_page()
        console_errors = []
        page_errors = []
        failed_requests = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on("requestfailed", lambda r: failed_requests.append(r.url))

        # ---------- home page ----------
        page.goto(base + "/", wait_until="domcontentloaded")
        wait_for_js(page, "document.querySelectorAll('#ex-tbody tr').length >= 50 && document.getElementById('ex-status').textContent.includes('3,144')", 20000)
        txt = page.inner_text("#ex-status")
        check("home: explorer loads 3,144 counties", "3,144 of 3,144" in txt, txt)
        check("home: first page shows 50 rows", page.locator("#ex-tbody tr").count() == 50, page.locator("#ex-tbody tr").count())
        check("home: title length ok", 55 <= len(page.title()) <= 65, (len(page.title()), page.title()))
        check("home: H1 present", "US County Rent & Natural Hazard Risk Database" in page.inner_text("h1"))
        check("home: no console errors on load", len(console_errors) == 0, console_errors[:3])
        check("home: no page errors on load", len(page_errors) == 0, page_errors[:3])
        check("home: no failed requests", len(failed_requests) == 0, failed_requests[:3])

        # GA4 Consent Mode v2 + consent banner
        check("consent: banner visible on first visit", page.locator("#cookie-banner.is-open").count() == 1, page.locator("#cookie-banner").count())
        dl = page.evaluate(DATALAYER_JS)
        check("GA4: consent default is denied for all storage types",
              dl["consent"] == {"ad_storage": "denied", "ad_user_data": "denied", "ad_personalization": "denied", "analytics_storage": "denied", "wait_for_update": 500},
              dl["consent"])
        check("GA4: config uses G-MY6WX80BKC with path-only page_location",
              bool(dl["configs"]) and dl["configs"][-1][0] == "G-MY6WX80BKC" and dl["configs"][-1][1].get("page_location") == base + "/",
              dl["configs"][-1] if dl["configs"] else None)
        check("GA4: no cookie/analytics hit before consent", len(ctx.cookies()) == 0, [c["name"] for c in ctx.cookies()])
        page.click('#cookie-banner [data-consent-choice="granted"]')
        page.wait_for_timeout(350)
        check("consent: Accept stores rentriskatlas_consent=granted", page.evaluate("localStorage.getItem('rentriskatlas_consent')") == "granted")
        dl2 = page.evaluate(DATALAYER_JS)
        check("consent: Accept sends Consent Mode update analytics_storage=granted", dl2["update"] == {"analytics_storage": "granted"}, dl2["update"])
        check("consent: banner closes after choice", page.locator("#cookie-banner.is-open").count() == 0)
        check("consent: footer Cookie settings button added", page.locator(".site-footer [data-cookie-settings]").count() == 1)
        page.click(".site-footer [data-cookie-settings]")
        page.wait_for_timeout(300)
        check("consent: Cookie settings reopens banner", page.locator("#cookie-banner.is-open").count() == 1)
        page.click('#cookie-banner [data-consent-choice="denied"]')
        page.wait_for_timeout(350)
        dl3 = page.evaluate(DATALAYER_JS)
        check("consent: Decline sends Consent Mode update analytics_storage=denied", dl3["update"] == {"analytics_storage": "denied"} and page.evaluate("localStorage.getItem('rentriskatlas_consent')") == "denied", dl3["update"])

        # search
        page.fill("#ex-q", "Los Angeles")
        wait_for_js(page, "document.querySelector('#ex-status').textContent.includes('of 3,144') && !document.querySelector('#ex-status').textContent.includes('3,144 of 3,144')", 5000)
        page.wait_for_timeout(200)
        rows = page.locator("#ex-tbody tr")
        check("search: Los Angeles returns results", rows.count() >= 1, rows.count())
        first_href = page.locator("#ex-tbody tr").first.locator("a.rowlink").get_attribute("href")
        first_name = page.locator("#ex-tbody tr").first.locator("a.rowlink").inner_text()
        check("search: top result links to county profile", first_href == "counties/ca-los-angeles-county.html", (first_name, first_href))
        st = page.inner_text("#ex-status")
        check("search: result count smaller than total", "3,144 of 3,144" not in st, st)

        # reset
        page.click("#ex-reset")
        wait_for_js(page, "document.getElementById('ex-status').textContent.includes('3,144 of 3,144')", 5000)
        check("reset: restores all counties", page.input_value("#ex-q") == "")

        # state filter
        page.select_option("#ex-state", "CA")
        wait_for_js(page, "document.getElementById('ex-status').textContent.includes('58 of 3,144')", 5000)
        check("filter: state CA → 58 counties", "58 of 3,144" in page.inner_text("#ex-status"), page.inner_text("#ex-status"))
        # rating filter within CA
        page.select_option("#ex-rating", "Very High")
        wait_for_js(page, "document.getElementById('ex-status').textContent.includes('9 of 3,144')", 5000)
        check("filter: CA + Very High → 9 counties", "9 of 3,144" in page.inner_text("#ex-status"), page.inner_text("#ex-status"))
        active = page.inner_text("#ex-active")
        check("filter pills shown", "State: California" in active and "Risk: Very High" in active, active)

        # rent range filter
        page.click("#ex-reset")
        wait_for_js(page, "document.getElementById('ex-status').textContent.includes('3,144 of 3,144')", 5000)
        page.fill("#ex-min", "4000")
        page.dispatch_event("#ex-min", "change")
        wait_for_js(page, "!document.getElementById('ex-status').textContent.includes('3,144 of 3,144')", 5000)
        page.fill("#ex-max", "5000")
        page.dispatch_event("#ex-max", "change")
        page.wait_for_timeout(250)
        rents = page.eval_on_selector_all("#ex-tbody tr", "trs => trs.map(tr => tr.children[5].textContent.replace(/[^0-9]/g,''))")
        rents = [int(x) for x in rents if x]
        check("filter: rent range 4000–5000 (non-empty, all within range)", len(rents) > 0 and all(4000 <= r <= 5000 for r in rents), rents[:10])
        page.click("#ex-reset")
        wait_for_js(page, "document.getElementById('ex-status').textContent.includes('3,144 of 3,144')", 5000)

        # sorting by risk score
        page.click('#ex-thead button[data-sort="risk"]')
        page.wait_for_timeout(250)
        top_name = page.locator("#ex-tbody tr").first.locator("a.rowlink").inner_text()
        top_score = page.locator("#ex-tbody tr").first.locator("td").nth(9).inner_text().strip()
        check("sort: risk score descending puts highest first", float(top_score) >= 99.0, (top_name, top_score))
        check("sort: aria-sort set", page.get_attribute('#ex-thead th[aria-sort="descending"] button', "data-sort") == "risk")

        # compare tray
        page.click("#ex-reset")
        wait_for_js(page, "document.getElementById('ex-status').textContent.includes('3,144 of 3,144')", 5000)
        page.locator("#ex-tbody input[type=checkbox]").nth(0).check()
        page.locator("#ex-tbody input[type=checkbox]").nth(1).check()
        page.wait_for_timeout(200)
        cmp_txt = page.inner_text("#ex-compare")
        check("compare: panel shows 2 counties and measures", "2 of 4" in cmp_txt and "2-bedroom FMR" in cmp_txt and "Expected annual loss" in cmp_txt, cmp_txt[:120])
        check("compare: row marked selected", page.locator("#ex-tbody tr.selected").count() == 2, page.locator("#ex-tbody tr.selected").count())
        page.click("#ex-compare button[data-uncmp]")
        page.wait_for_timeout(150)
        check("compare: remove one county", "1 of 4" in page.inner_text("#ex-compare"), page.inner_text("#ex-compare")[:60])
        page.click("#ex-cmp-clear")
        page.wait_for_timeout(150)
        check("compare: clear restores empty state", "Tick up to four counties" in page.inner_text("#ex-compare"))

        # pagination
        page.click('#ex-pager button[data-page="2"]')
        page.wait_for_timeout(200)
        check("pager: page 2 shows rows 51–100", "Rows 51–100 of 3,144" in page.inner_text("#ex-pager"), page.inner_text("#ex-pager")[-80:])
        page.click('#ex-pager button[data-page="1"]')
        page.wait_for_timeout(150)

        # no-match state
        page.fill("#ex-q", "zzzzzznotacounty")
        page.wait_for_timeout(400)
        check("search: no-match message shown", "No counties match" in page.inner_text("#ex-tbody"), page.inner_text("#ex-tbody")[:80])
        page.click("#ex-reset")
        page.wait_for_timeout(200)

        # URL query params on load (fresh page)
        page2 = ctx.new_page()
        errs2 = []
        page2.on("console", lambda m: errs2.append(m.text) if m.type == "error" else None)
        page2.goto(base + "/?st=TX&q=Harris", wait_until="domcontentloaded")
        wait_for_js(page2, "document.querySelectorAll('#ex-tbody tr').length >= 1 && document.getElementById('ex-status').textContent.includes('of 3,144')", 15000)
        t2 = page2.inner_text("#ex-tbody")
        check("deep link: ?st=TX&q=Harris filters on load", "Harris County" in t2 and "3,144 of 3,144" not in page2.inner_text("#ex-status"), page2.inner_text("#ex-status"))
        check("deep link: no console errors", len(errs2) == 0, errs2[:3])
        dl_p2 = page2.evaluate(DATALAYER_JS)
        check("GA4: page_location strips ?q= search text on deep link",
              bool(dl_p2["configs"]) and dl_p2["configs"][-1][1].get("page_location") == base + "/", dl_p2["configs"][-1] if dl_p2["configs"] else None)
        page2.close()

        # desktop screenshot of home
        page.screenshot(path=os.path.join(SHOTS, "local-home-desktop.png"), full_page=False)
        page.evaluate("document.getElementById('explorer').scrollIntoView()")
        page.wait_for_timeout(200)
        page.screenshot(path=os.path.join(SHOTS, "local-explorer-desktop.png"), full_page=False)

        # ---------- state page ----------
        console_errors.clear(); page_errors.clear(); failed_requests.clear()
        page.goto(base + "/states/california.html", wait_until="domcontentloaded")
        check("state: H1", "California Rent & Natural Hazard Risk by County" in page.inner_text("h1"))
        check("state: all 58 county rows have anchors", page.locator("tr[id^='c']").count() == 58, page.locator("tr[id^='c']").count())
        check("state: shows state median rent $1,725", "$1,725" in page.inner_text("main"))
        check("state: includes checklist & sources", "renter & insurance checklist" in page.inner_text("main") and "FY27_FMRs.xlsx" in page.content())
        check("state: no console/page errors", len(console_errors) == 0 and len(page_errors) == 0, console_errors[:3] + page_errors[:3])
        page.screenshot(path=os.path.join(SHOTS, "local-state-desktop.png"), full_page=False)

        # state page: anchor jump works
        page.goto(base + "/states/california.html#c06037", wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        in_view = page.evaluate("(() => { const el = document.getElementById('c06037'); if(!el) return false; const r = el.getBoundingClientRect(); return r.top >= 0 && r.top < window.innerHeight - 60 && r.bottom > 0; })()")
        pos = page.evaluate("(() => { const el = document.getElementById('c06037'); if(!el) return null; const r = el.getBoundingClientRect(); return [Math.round(r.top), window.innerHeight, Math.round(window.scrollY)]; })()")
        check("state: #c06037 anchor scrolls to Los Angeles County row", in_view, pos)

        # ---------- county pages ----------
        console_errors.clear(); page_errors.clear(); failed_requests.clear()
        page.goto(base + "/counties/ca-los-angeles-county.html", wait_until="domcontentloaded")
        body = page.inner_text("main")
        check("county: H1", "Los Angeles County, California" in page.inner_text("h1"))
        check("county: shows FY2027 2BR FMR $2,964", "$2,964" in body)
        check("county: shows NRI score 100.0 and Very High", "100.0" in body and "Very High" in body)
        check("county: shows all 18 hazards", all(h in body for h in ["Avalanche", "Coastal Flooding", "Cold Wave", "Drought", "Earthquake", "Hail", "Heat Wave", "Hurricane", "Ice Storm", "Inland Flooding", "Landslide", "Lightning", "Strong Wind", "Tornado", "Tsunami", "Volcanic Activity", "Wildfire", "Winter Weather"]))
        check("county: LeaseOrbit + StormOrbit links", page.locator('a[href="https://leaseorbit.runlocaltools.com/"]').count() >= 1 and page.locator('a[href="https://stormorbit.runlocaltools.com/"]').count() >= 1)
        check("county: canonical present", page.locator('link[rel="canonical"]').get_attribute("href") == site_url + "counties/ca-los-angeles-county.html", page.locator('link[rel="canonical"]').get_attribute("href"))
        check("county: JSON-LD BreadcrumbList present", page.locator('script[type="application/ld+json"]').count() >= 1)
        check("county: CSP meta allows GA4 only", page.locator('meta[http-equiv="Content-Security-Policy"]').count() == 1 and "script-src 'self' https://www.googletagmanager.com" in page.locator('meta[http-equiv="Content-Security-Policy"]').get_attribute("content"))
        check("county: ga-init.js + consent.js loaded", page.locator('script[src$="assets/ga-init.js"]').count() == 1 and page.locator('script[src$="assets/consent.js"]').count() == 1)
        check("county: footer Cookie settings link present", page.locator(".site-footer [data-cookie-settings]").count() == 1)
        check("county: no console/page errors", len(console_errors) == 0 and len(page_errors) == 0, console_errors[:3] + page_errors[:3])
        page.screenshot(path=os.path.join(SHOTS, "local-county-desktop.png"), full_page=False)

        # multi-area county (Middlesex MA) and reevaluation county (Orange CA)
        page.goto(base + "/counties/ma-middlesex-county.html", wait_until="domcontentloaded")
        b2 = page.inner_text("main")
        check("multi-area county: lists Lowell HUD FMR area table", "Lowell, MA HUD Metro FMR Area" in b2 and "2 different HUD FMR areas" in b2)
        page.goto(base + "/counties/ca-orange-county.html", wait_until="domcontentloaded")
        b3 = page.inner_text("main")
        check("reeval county: HUD reevaluation callout", "HUD reevaluation pending" in b3 and "Santa Ana-Anaheim-Irvine" in b3)

        # ---------- mobile ----------
        mob = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        mob.route("https://www.googletagmanager.com/**", _ga_stub)
        mp = mob.new_page()
        m_err = []
        mp.on("console", lambda m: m_err.append(m.text) if m.type == "error" else None)
        mp.goto(base + "/", wait_until="domcontentloaded")
        wait_for_js(mp, "document.querySelectorAll('#ex-tbody tr').length >= 50", 15000)
        overflow = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("mobile home: no page-level horizontal overflow", overflow <= 2, overflow)
        mp.screenshot(path=os.path.join(SHOTS, "local-home-mobile.png"), full_page=False)
        mp.evaluate("document.getElementById('explorer').scrollIntoView()")
        mp.wait_for_timeout(200)
        mp.screenshot(path=os.path.join(SHOTS, "local-explorer-mobile.png"), full_page=False)
        tw = mp.evaluate("(() => { const w = document.querySelector('.explorer .table-wrap'); return w ? [w.scrollWidth, w.clientWidth] : null; })()")
        check("mobile explorer: table scrolls inside its wrapper", tw is not None and tw[0] > tw[1], tw)
        mp.goto(base + "/counties/ca-los-angeles-county.html", wait_until="domcontentloaded")
        overflow2 = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("mobile county page: no page-level horizontal overflow", overflow2 <= 2, overflow2)
        mp.screenshot(path=os.path.join(SHOTS, "local-county-mobile.png"), full_page=False)
        mp.goto(base + "/states/california.html", wait_until="domcontentloaded")
        overflow3 = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("mobile state page: no page-level horizontal overflow", overflow3 <= 2, overflow3)
        check("mobile: no console errors", len(m_err) == 0, m_err[:3])
        mob.close()

        # ---------- other pages ----------
        for path, marker in [("/states/", "US States"), ("/counties/", "Featured US County"), ("/about.html", "About RentRiskAtlas"),
                             ("/methodology.html", "Methodology & Data Sources"), ("/privacy.html", "Privacy Policy"),
                             ("/terms.html", "Terms of Use")]:
            console_errors.clear(); page_errors.clear()
            resp = page.goto(base + path, wait_until="domcontentloaded")
            check("page %s loads (200) with marker" % path, resp.status == 200 and marker in page.inner_text("body"), (resp.status if resp else None))
            check("page %s no console errors" % path, len(console_errors) == 0 and len(page_errors) == 0, console_errors[:2] + page_errors[:2])

        browser.close()
    httpd.shutdown()

    passed = sum(1 for _, ok, _ in results if ok)
    failed = len(results) - passed
    print("\n==== SMOKE SUMMARY: %d passed, %d failed ====" % (passed, failed))
    with open(LOG, "w", encoding="utf-8") as fh:
        fh.write("RentRiskAtlas local smoke test\n")
        for name, ok, extra in results:
            fh.write(("PASS " if ok else "FAIL ") + name + ((" :: " + str(extra)) if (extra and not ok) else "") + "\n")
        fh.write("\nTOTAL: %d passed, %d failed\n" % (passed, failed))
    print("log:", LOG)
    print("screenshots:", SHOTS)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
