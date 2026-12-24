#!/usr/bin/env python3
"""RentRiskAtlas — output & data-integrity verification.

Independent re-read of the raw federal files + checks of every generated HTML page:
  * HUD FY2027 and FY2026 revised FMRs, FEMA NRI v1.20 county values: all 3,144 counties compared
  * missing / NaN values, county counts, featured counts
  * <title> length, meta description length, canonical uniqueness, H1, JSON-LD parsing
  * internal links (relative and anchors) resolve; no "index.html" hrefs
  * no AdSense scripts; state anchor coverage; search index shards; sitemap; robots.txt

Usage: python3 scripts/verify_output.py
"""
import csv
import io
import json
import os
import re
import sys
import zipfile
from collections import Counter
from html.parser import HTMLParser

import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
BUILD = os.path.join(ROOT, "build")

fails = []
passes = []


def check(name, cond, detail=""):
    if cond:
        passes.append(name)
    else:
        fails.append((name, detail))
        print("FAIL", name, "::", str(detail)[:300])


def load_xlsx(path, patch=False):
    if patch:
        zin = zipfile.ZipFile(path)
        buf = io.BytesIO()
        zout = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("docProps/") and item.filename.endswith(".xml"):
                txt = data.decode("utf-8")
                txt = re.sub(r"2026-\s+(\d)-", lambda m: "2026-0%s-" % m.group(1), txt)
                data = txt.encode("utf-8")
            zout.writestr(item, data)
        zout.close()
        buf.seek(0)
        wb = openpyxl.load_workbook(buf, read_only=True, data_only=True)
    else:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    header = list(next(it))
    return [dict(zip(header, r)) for r in it if r[0] is not None]


def aggregate(rows, pop_field):
    terr = {"PR", "VI", "AS", "GU", "MP"}
    by = {}
    for r in rows:
        if r["stusps"] in terr:
            continue
        fips = str(r["fips"])[:5]
        if fips == "29056":
            continue  # non-county artifact row in HUD's file
        d = by.setdefault(fips, {})
        a = d.setdefault(r["hud_area_name"], {"pop": 0, "rows": 0, "fmr": [int(r["fmr_%d" % i]) for i in range(5)]})
        a["pop"] += int(r[pop_field] or 0)
        a["rows"] += 1
    out = {}
    for fips, areas in by.items():
        prim = sorted(areas.items(), key=lambda kv: (-kv[1]["pop"], -kv[1]["rows"], kv[0]))[0]
        out[fips] = {"area": prim[0], "fmr": prim[1]["fmr"], "areas": areas}
    return out


def main():
    data = json.load(open(os.path.join(BUILD, "dataset.json"), encoding="utf-8"))
    meta, counties, states = data["meta"], data["counties"], data["states"]
    by_fips = {c["fips"]: c for c in counties}
    check("dataset county count == 3144", len(counties) == 3144, len(counties))
    check("dataset state count == 51", len(states) == 51, len(states))
    check("featured county count == 150", meta["featured_counties"] == 150 and sum(1 for c in counties if c["featured"]) == 150, meta["featured_counties"])
    check("state featured >= 1 each", all(len(s["featured"]) >= 1 for s in states), [s["abbr"] for s in states if not s["featured"]])

    # ---------- 1. independent comparison with raw HUD FY2027 ----------
    h27 = aggregate(load_xlsx(os.path.join(RAW, "FY27_FMRs.xlsx")), "pop2024")
    check("HUD FY27 aggregated counties == 3144", len(h27) == 3144, len(h27))
    fmr_mismatch = [f for f, c in by_fips.items() if h27[f]["fmr"] != c["fmr"] or h27[f]["area"] != c["hud_area"]]
    check("all 3,144 FY2027 FMRs and headline HUD areas match raw HUD file", not fmr_mismatch, fmr_mismatch[:5])

    h26 = aggregate(load_xlsx(os.path.join(RAW, "FY26_FMRs_revised.xlsx"), patch=True), "pop2023")
    fmr26_mismatch = []
    for f, c in by_fips.items():
        areas = h26[f]["areas"]
        a = areas.get(c["hud_area"])
        if a is None:
            a = sorted(areas.items(), key=lambda kv: (-kv[1]["pop"], -kv[1]["rows"], kv[0]))[0][1]
        if a["fmr"] != c["fmr26"]:
            fmr26_mismatch.append(f)
    check("all 3,144 FY2026 FMRs match revised FY2026 HUD file", not fmr26_mismatch, fmr26_mismatch[:5])

    # YoY recompute
    yoy_bad = []
    for f, c in by_fips.items():
        for i in range(5):
            exp = round((c["fmr"][i] - c["fmr26"][i]) / c["fmr26"][i] * 100.0, 1)
            if c["yoy"][i] != exp:
                yoy_bad.append((f, i))
    check("all FY2026→FY2027 change percentages recompute", not yoy_bad, yoy_bad[:5])

    # ---------- 2. independent comparison with raw FEMA NRI ----------
    nri_rows = [r for r in csv.DictReader(open(os.path.join(RAW, "nri_raw", "NRI_Table_Counties.csv"), newline="", encoding="utf-8-sig"))
                if r["STATEABBRV"] not in ("PR", "VI", "AS", "GU", "MP")]
    check("NRI 50 states + DC rows == 3144", len(nri_rows) == 3144, len(nri_rows))
    nri_bad = []
    hazards = [h["code"] for h in meta["hazards"]]
    for r in nri_rows:
        f = r["STCOFIPS"]
        c = by_fips.get(f)
        if c is None:
            nri_bad.append(("missing", f))
            continue
        n = c["nri"]
        if abs(n["risk_score"] - float(r["RISK_SCORE"])) > 1e-9 or n["risk_rating"] != r["RISK_RATNG"]:
            nri_bad.append(("risk", f))
        if abs(n["eal_total"] - float(r["EAL_VALT"])) > 1e-3:
            nri_bad.append(("eal", f))
        if abs(n["sovi_score"] - float(r["SOVI_SCORE"])) > 1e-9 or abs(n["resl_score"] - float(r["RESL_SCORE"])) > 1e-9:
            nri_bad.append(("sovi/resl", f))
        for code in hazards:
            raw = (r[code + "_RISKS"] or "").strip()
            h = c["hazards"][code]
            if raw == "":
                if "score" in h:
                    nri_bad.append(("hazard-should-be-na", f, code))
            else:
                if "score" not in h or abs(h["score"] - float(raw)) > 1e-9 or h["rating"] != r[code + "_RISKR"]:
                    nri_bad.append(("hazard", f, code))
    check("all 3,144 counties' NRI scores, ratings, EAL, SoVI, RESL and 18 hazard scores match raw NRI CSV", not nri_bad, nri_bad[:5])

    # ---------- 3. missing / NaN ----------
    req_paths = [("fmr", lambda c: all(isinstance(v, int) and v > 0 for v in c["fmr"])),
                 ("fmr26", lambda c: all(isinstance(v, int) and v > 0 for v in c["fmr26"])),
                 ("pop2024", lambda c: isinstance(c["pop2024"], int) and c["pop2024"] > 0),
                 ("risk_score", lambda c: isinstance(c["nri"]["risk_score"], (int, float)) and c["nri"]["risk_score"] == c["nri"]["risk_score"]),
                 ("risk_rating", lambda c: c["nri"]["risk_rating"] in ("Very Low", "Relatively Low", "Relatively Moderate", "Relatively High", "Very High")),
                 ("eal_total", lambda c: isinstance(c["nri"]["eal_total"], (int, float)) and c["nri"]["eal_total"] > 0),
                 ("sovi/resl", lambda c: isinstance(c["nri"]["sovi_score"], (int, float)) and isinstance(c["nri"]["resl_score"], (int, float))),
                 ("hud_area", lambda c: bool(c["hud_area"])),
                 ("population", lambda c: c["nri"]["population"] > 0)]
    bad_fields = []
    for c in counties:
        for nm, fn in req_paths:
            try:
                ok = fn(c)
            except Exception:
                ok = False
            if not ok:
                bad_fields.append((c["fips"], nm))
    check("zero missing/NaN core values across 3,144 counties", not bad_fields, bad_fields[:8])
    # explicit JSON NaN scan of the downloadable dataset
    full_text = open(os.path.join(ROOT, "data", "counties-full.json"), encoding="utf-8").read()
    check("counties-full.json contains no NaN / Infinity", ("NaN" not in full_text and "Infinity" not in full_text), "")

    # ---------- 4. spot checks (3 counties) ----------
    spots = {
        "06037": {"fmr2": 2964, "fmr26_2": 2903, "risk": 100.0, "rating": "Very High", "eal": 7601846373.1585455},
        "17031": {"fmr2": 2011, "fmr26_2": 1781, "risk": 100.0, "rating": "Very High", "eal": None},
        "48201": {"fmr2": 1497, "fmr26_2": 1573, "risk": 99.9, "rating": "Very High", "eal": None},
    }
    print("\nSpot checks (dataset vs raw files):")
    for f, exp in spots.items():
        c = by_fips[f]
        raw = next(r for r in nri_rows if r["STCOFIPS"] == f)
        row_ok = (c["fmr"][2] == exp["fmr2"] and c["fmr26"][2] == exp["fmr26_2"]
                  and abs(c["nri"]["risk_score"] - float(raw["RISK_SCORE"])) < 1e-9
                  and c["nri"]["risk_rating"] == raw["RISK_RATNG"]
                  and abs(c["nri"]["eal_total"] - float(raw["EAL_VALT"])) < 1e-3)
        check("spot check " + f, row_ok, (c["fmr"][2], c["fmr26"][2], c["nri"]["risk_score"], c["nri"]["risk_rating"]))
        print("  {} {}: FY27 2BR ${:,} · FY26 2BR ${:,} · NRI {:.1f} {} · EAL ${:,.0f}".format(
            f, c["name"], c["fmr"][2], c["fmr26"][2], c["nri"]["risk_score"], c["nri"]["risk_rating"], c["nri"]["eal_total"]))
        # also confirm the same numbers appear in the HTML for the featured ones
        if c["featured"]:
            hp = os.path.join(ROOT, "counties", c["slug"] + ".html")
            h = open(hp, encoding="utf-8").read() if os.path.exists(hp) else ""
            check("spot HTML " + f, ("${:,}".format(c["fmr"][2]) in h) and ("{:.1f}".format(c["nri"]["risk_score"]) in h), hp)

    # ---------- 5. HTML page checks ----------
    pages = []
    for dirpath, _, files in os.walk(ROOT):
        if os.sep + ".git" in dirpath or os.sep + "scripts" in dirpath or os.sep + "build" in dirpath or os.sep + "raw" in dirpath:
            continue
        for fn in files:
            if fn.endswith(".html"):
                pages.append(os.path.join(dirpath, fn))
    pages = sorted(pages)
    expected_pages = 1 + 1 + 51 + 1 + 150 + 5  # home, states idx, states, counties idx, counties, about/method/privacy/terms/404
    check("HTML page count == 209 (incl. 404)", len(pages) == 209, len(pages))

    class P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.title = ""
            self.in_title = False
            self.h1 = 0
            self.meta = {}
            self.links = []
            self.canon = None
            self.ld = []
            self.in_ld = False
            self.ld_buf = ""
            self.ids = set()
            self.scripts = []
            self.anchor_hrefs = []
            self.in_a = False

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if "id" in a:
                self.ids.add(a["id"])
            if tag == "title":
                self.in_title = True
            if tag == "h1":
                self.h1 += 1
            if tag == "meta":
                k = a.get("name") or a.get("property")
                if k:
                    self.meta[k] = a.get("content", "")
            if tag == "link":
                if a.get("rel") == "canonical":
                    self.canon = a.get("href")
                if a.get("rel") in ("stylesheet", "icon"):
                    self.links.append(a.get("href", ""))
                if a.get("href"):
                    self.links.append(a.get("href", ""))
            if tag == "a" and "href" in a:
                self.links.append(a["href"])
                self.anchor_hrefs.append(a["href"])
            if tag == "script":
                if a.get("type") == "application/ld+json":
                    self.in_ld = True
                    self.ld_buf = ""
                if a.get("src"):
                    self.links.append(a["src"])
                    self.scripts.append(a["src"])

        def handle_endtag(self, tag):
            if tag == "title":
                self.in_title = False
            if tag == "script" and self.in_ld:
                self.in_ld = False
                self.ld.append(self.ld_buf)

        def handle_data(self, data):
            if self.in_title:
                self.title += data
            if self.in_ld:
                self.ld_buf += data

    parsed = {}
    title_counts = Counter()
    canon_counts = Counter()
    title_bad, desc_bad, h1_bad, canon_bad, ld_bad, link_bad = [], [], [], [], [], []
    index_href_bad, abs_href_bad, adsense = [], [], []
    ga_missing, csp_bad, ga_id_bad = [], [], []
    CSP_REQUIRED = ("script-src 'self' https://www.googletagmanager.com",
                    "connect-src 'self' https://www.google-analytics.com",
                    "default-src 'self'", "object-src 'none'")
    for p in pages:
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        h = open(p, encoding="utf-8").read()
        pr = P()
        pr.feed(h)
        parsed[rel] = pr
        if ("assets/ga-init.js" not in h or "assets/consent.js" not in h
                or "G-MY6WX80BKC" not in open(os.path.join(ROOT, "assets", "ga-init.js"), encoding="utf-8").read()):
            ga_missing.append(rel)
        if not all(token in h for token in CSP_REQUIRED) or "Content-Security-Policy" not in h:
            csp_bad.append(rel)
        if rel == "404.html":
            continue
        if not (55 <= len(pr.title) <= 65):
            title_bad.append((rel, len(pr.title), pr.title))
        desc = pr.meta.get("description", "")
        if not (140 <= len(desc) <= 160):
            desc_bad.append((rel, len(desc)))
        if pr.h1 != 1:
            h1_bad.append((rel, pr.h1))
        if not pr.canon:
            canon_bad.append((rel, "missing"))
        else:
            canon_counts[pr.canon] += 1
        title_counts[pr.title] += 1
        for block in pr.ld:
            try:
                json.loads(block)
            except Exception as e:
                ld_bad.append((rel, str(e)))
        if "adsbygoogle" in h or "googlesyndication" in h or "pagead2" in h:
            adsense.append(rel)
        for l in pr.links:
            if l.startswith("index.html") or "/index.html" in l:
                index_href_bad.append((rel, l))
            if l.startswith("/"):
                abs_href_bad.append((rel, l))

    check("all pages: title length 55–65", not title_bad, title_bad[:5])
    check("all pages: meta description length 140–160", not desc_bad, desc_bad[:5])
    check("all pages: exactly one H1", not h1_bad, h1_bad[:5])
    check("all pages: canonical present & unique", not canon_bad and all(v == 1 for v in canon_counts.values()),
          [x for x in canon_counts.items() if x[1] > 1][:3])
    check("all pages: titles unique", all(v == 1 for v in title_counts.values()), [x for x in title_counts.items() if x[1] > 1][:3])
    check("all pages: JSON-LD parses", not ld_bad, ld_bad[:5])
    check("no href points at index.html", not index_href_bad, index_href_bad[:5])
    check("no root-absolute hrefs (except 404 page)", not abs_href_bad, abs_href_bad[:5])
    check("no AdSense / ad scripts present", not adsense, adsense[:5])
    check("all pages: GA4 ga-init.js + consent.js present", not ga_missing, ga_missing[:5])
    check("all pages: CSP allows GA4 only (googletagmanager + google-analytics)", not csp_bad, csp_bad[:5])

    # link resolution
    def target_path(src_rel, href):
        href = href.split("#")[0].split("?")[0]
        if not href:
            return src_rel, True
        base = os.path.dirname(src_rel)
        path = os.path.normpath(os.path.join(base, href)).replace(os.sep, "/")
        return path, False

    def resolve(path):
        if path.endswith("/"):
            path = path + "index.html"
        if os.path.isdir(os.path.join(ROOT, path)):
            path = path + "/index.html"
        return path

    for rel, pr in parsed.items():
        for href in pr.anchor_hrefs:
            if re.match(r"^(https?:|mailto:|tel:|#)", href):
                continue
            path, same = target_path(rel, href)
            if href.startswith("/"):
                continue
            rp = resolve(path)
            if not os.path.exists(os.path.join(ROOT, rp)):
                link_bad.append((rel, href, rp))
                continue
            if "#" in href and href.split("#", 1)[1]:
                frag = href.split("#", 1)[1]
                tgt = parsed.get(rp)
                if tgt is None:
                    link_bad.append((rel, href, "no parsed target"))
                elif frag not in tgt.ids:
                    link_bad.append((rel, href, "missing anchor " + frag))
    check("all internal links and anchors resolve (0 broken)", not link_bad, link_bad[:8])

    # state pages: all counties anchors present
    anchor_total = 0
    state_missing = []
    for s in states:
        rel = "states/{}.html".format(s["slug"])
        pr = parsed.get(rel)
        if pr is None:
            state_missing.append((rel, "missing page"))
            continue
        ids = {i for i in pr.ids if i.startswith("c") and len(i) == 6}
        anchor_total += len(ids)
        if len(ids) != s["n_counties"]:
            state_missing.append((rel, len(ids), s["n_counties"]))
    check("state pages contain a row anchor for every county (3,144 total)", anchor_total == 3144 and not state_missing, (anchor_total, state_missing[:3]))

    # county pages contain 18 hazards, tools links, sources
    haz_names = [h["name"] for h in meta["hazards"]]
    county_issues = []
    feat = [c for c in counties if c["featured"]]
    for c in feat:
        rel = "counties/{}.html".format(c["slug"])
        h = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        if not all(n in h for n in haz_names):
            county_issues.append((rel, "hazard names"))
        if "leaseorbit.runlocaltools.com" not in h or "stormorbit.runlocaltools.com" not in h:
            county_issues.append((rel, "tools links"))
        if "NRI_Table_Counties" not in h and "nri/v120" not in h:
            county_issues.append((rel, "source link"))
        if "FY2027" not in h:
            county_issues.append((rel, "FY2027"))
    check("all 150 county pages include 18 hazards, LeaseOrbit/StormOrbit links and sources", not county_issues, county_issues[:5])

    # home page explorer scaffolding
    home = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    for token in ['id="ex-q"', 'id="ex-state"', 'id="ex-rating"', 'id="ex-sort"', 'id="ex-min"', 'id="ex-max"',
                  'id="ex-reset"', 'id="ex-tbody"', 'id="ex-thead"', 'id="ex-pager"', 'id="ex-compare"', 'assets/app.js']:
        check("home contains " + token, token in home, token)

    # ---------- 6. search index shards ----------
    man = json.load(open(os.path.join(ROOT, "data", "manifest.json"), encoding="utf-8"))
    total = 0
    shard_ok = True
    fips_seen = set()
    for sh in man["shards"]:
        arr = json.load(open(os.path.join(ROOT, sh), encoding="utf-8"))
        total += len(arr)
        for row in arr:
            if len(row) != len(man["fields"]):
                shard_ok = False
            fips_seen.add(row[0])
            c = by_fips[row[0]]
            if row[6] != c["fmr"][2] or abs(row[10] - round(c["nri"]["risk_score"], 1)) > 1e-9:
                shard_ok = False
    check("search shards: 3,144 rows, consistent field counts and values", total == 3144 and shard_ok and len(fips_seen) == 3144, (total, len(fips_seen), shard_ok))
    # every href in shards resolves
    shard_href_bad = []
    hrefs = set()
    for sh in man["shards"]:
        for row in json.load(open(os.path.join(ROOT, sh), encoding="utf-8")):
            hrefs.add(row[-1])
    for hf in hrefs:
        path = hf.split("#")[0]
        if not os.path.exists(os.path.join(ROOT, path)):
            shard_href_bad.append(hf)
    check("search index hrefs all exist", not shard_href_bad, shard_href_bad[:5])

    # ---------- 7. sitemap / robots / assets ----------
    sm = open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()
    locs = re.findall(r"<loc>([^<]+)</loc>", sm)
    site_url = meta["site_url"]
    sm_bad = []
    for loc in locs:
        assert loc.startswith(site_url), loc
        p = loc[len(site_url):]
        if p.endswith("/"):
            p = p + "index.html"
        if not os.path.exists(os.path.join(ROOT, p)):
            sm_bad.append(loc)
    check("sitemap: all URLs resolve and count == 208", not sm_bad and len(locs) == 208, (len(locs), sm_bad[:3]))
    robots = open(os.path.join(ROOT, "robots.txt"), encoding="utf-8").read()
    check("robots.txt references sitemap", (site_url + "sitemap.xml") in robots, robots[:120])
    host = site_url.split("//", 1)[1].split("/", 1)[0]
    cname_path = os.path.join(ROOT, "CNAME")
    check("CNAME file matches site_url host", os.path.exists(cname_path) and open(cname_path, encoding="utf-8").read().strip() == host,
          open(cname_path, encoding="utf-8").read().strip() if os.path.exists(cname_path) else "missing")
    for asset in ["assets/style.css", "assets/app.js", "assets/favicon.svg", "assets/og-image.png",
                  "assets/ga-init.js", "assets/consent.js", ".nojekyll",
                  "data/manifest.json", "data/counties-full.json"]:
        check("asset exists: " + asset, os.path.exists(os.path.join(ROOT, asset)), asset)

    print("\n==== SUMMARY ====")
    print("PASS:", len(passes), " FAIL:", len(fails))
    if fails:
        print("FAILURES:")
        for n, d in fails:
            print(" -", n, "::", str(d)[:300])
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
