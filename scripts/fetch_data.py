#!/usr/bin/env python3
"""RentRiskAtlas — download the official federal source files into data/raw/.

Files:
  data/raw/FY27_FMRs.xlsx                 HUD FY2027 Fair Market Rents, county level (effective Oct 1, 2026)
  data/raw/FY26_FMRs_revised.xlsx         HUD FY2026 Fair Market Rents, revised (May 21, 2026)
  data/raw/FY27_ReevaluationRequests.pdf  HUD FY2027 reevaluation requests (areas where FY2026 FMRs remain in effect)
  data/raw/FY27_Public_FMR_Methodology.pdf HUD FY2027 FMR methodology
  data/raw/NRI_Table_Counties.zip         FEMA National Risk Index v1.20 (Dec 2025) county table
  data/raw/nri_raw/NRI_Table_Counties.csv extracted from the zip

HUD files download with a plain HTTPS request. fema.gov's CDN refuses non-browser
clients with HTTP 403, so the NRI zip is fetched with headless Chromium (Playwright)
when needed. data/raw/ is git-ignored; this script plus scripts/build_*.py can rebuild
the whole site from scratch.

Usage: python3 scripts/fetch_data.py
"""
import hashlib
import io
import json
import os
import sys
import urllib.request
import zipfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
os.makedirs(RAW, exist_ok=True)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

HUD_FILES = {
    "FY27_FMRs.xlsx": "https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27_FMRs.xlsx",
    "FY26_FMRs_revised.xlsx": "https://www.huduser.gov/portal/datasets/fmr/fmr2026/FY26_FMRs_revised.xlsx",
    "FY27_ReevaluationRequests.pdf": "https://www.huduser.gov/portal/datasets/fmr/fmr2027/Reevaluation-Requests-FY27-FMRs.pdf",
    "FY27_Public_FMR_Methodology.pdf": "https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27-Public-FMR-Methodology.pdf",
}
NRI_URL = "https://www.fema.gov/about/reports-and-data/openfema/nri/v120/NRI_Table_Counties.zip"
NRI_NAME = "NRI_Table_Counties.zip"
NRI_PAGE = "https://www.fema.gov/about/reports-and-data/openfema/nri/v120"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def http_get(url, out):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    with open(out, "wb") as fh:
        fh.write(data)
    return len(data)


def fetch_fema_zip(url, out):
    """fema.gov returns 403 to curl/urllib; use headless Chromium's download."""
    try:
        n = http_get(url, out)
        if zipfile.is_zipfile(out):
            return n
    except Exception as e:
        print("  plain HTTP failed ({}), falling back to headless Chromium".format(e))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(accept_downloads=True, user_agent=UA)
        pg = ctx.new_page()
        try:
            pg.goto(NRI_PAGE, wait_until="domcontentloaded", timeout=60000)
        except Exception:
            pass
        with pg.expect_download(timeout=180000) as dl:
            pg.evaluate("u => { const a = document.createElement('a'); a.href = u; a.click(); }", url)
        d = dl.value
        d.save_as(out)
        b.close()
    return os.path.getsize(out)


def main():
    record = {"retrieved_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "files": {}}
    ok = True
    for name, url in HUD_FILES.items():
        out = os.path.join(RAW, name)
        try:
            if name.endswith(".xlsx"):
                if os.path.exists(out) and os.path.getsize(out) > 100000:
                    size = os.path.getsize(out)
                    print("exists", name, size)
                else:
                    size = http_get(url, out)
                    print("downloaded", name, size)
            else:
                size = http_get(url, out)
                print("downloaded", name, size)
            record["files"][name] = {"url": url, "bytes": size, "sha256": sha256(out)}
        except Exception as e:
            ok = False
            print("FAILED", name, e)
    out = os.path.join(RAW, NRI_NAME)
    try:
        size = fetch_fema_zip(NRI_URL, out)
        print("downloaded", NRI_NAME, size)
        record["files"][NRI_NAME] = {"url": NRI_URL, "bytes": size, "sha256": sha256(out)}
        with zipfile.ZipFile(out) as z:
            z.extractall(os.path.join(RAW, "nri_raw"))
        print("extracted NRI_Table_Counties.csv etc. to data/raw/nri_raw/")
    except Exception as e:
        ok = False
        print("FAILED", NRI_NAME, e)
    with open(os.path.join(RAW, "SOURCES.json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=1)
    print("wrote data/raw/SOURCES.json")
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
