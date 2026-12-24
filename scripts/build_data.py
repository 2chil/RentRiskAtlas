#!/usr/bin/env python3
"""RentRiskAtlas — data build step.

Reads the official source files in ../data/ (HUD FY2027 + FY2026 revised FMR workbooks,
FEMA National Risk Index v1.20 county table) and writes build/dataset.json containing
3,144 matched county records (50 states + DC) with real, source-verified values only.

Usage:
    python3 scripts/build_data.py
"""
import csv
import io
import json
import math
import os
import re
import statistics
import zipfile
from collections import defaultdict, Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
BUILD = os.path.join(ROOT, "build")
os.makedirs(BUILD, exist_ok=True)

BUILD_DATE = os.environ.get("RRATLAS_BUILD_DATE", "2026-12-25")
SITE_URL = os.environ.get("RRATLAS_SITE_URL", "https://rentriskatlas.runlocaltools.com/")

HUD_27 = os.path.join(DATA, "raw", "FY27_FMRs.xlsx")
HUD_26 = os.path.join(DATA, "raw", "FY26_FMRs_revised.xlsx")
NRI_CSV = os.path.join(DATA, "raw", "nri_raw", "NRI_Table_Counties.csv")

HUD_27_URL = "https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27_FMRs.xlsx"
HUD_26_URL = "https://www.huduser.gov/portal/datasets/fmr/fmr2026/FY26_FMRs_revised.xlsx"
HUD_PAGE = "https://www.huduser.gov/portal/datasets/fmr.html"
NRI_PAGE = "https://www.fema.gov/about/reports-and-data/openfema/nri/v120"
NRI_URL = "https://www.fema.gov/about/reports-and-data/openfema/nri/v120/NRI_Table_Counties.zip"
REEVAL_URL = "https://www.huduser.gov/portal/datasets/fmr/fmr2027/Reevaluation-Requests-FY27-FMRs.pdf"

TERRITORIES = {"PR", "VI", "AS", "GU", "MP"}
NE_STATES = {"CT", "ME", "MA", "NH", "RI", "VT"}

# FEMA NRI v1.20 hazard codes (order follows the NRI data dictionary)
HAZARDS = [
    ("AVLN", "Avalanche"),
    ("CFLD", "Coastal Flooding"),
    ("CWAV", "Cold Wave"),
    ("DRGT", "Drought"),
    ("ERQK", "Earthquake"),
    ("HAIL", "Hail"),
    ("HWAV", "Heat Wave"),
    ("HRCN", "Hurricane"),
    ("ISTM", "Ice Storm"),
    ("IFLD", "Inland Flooding"),
    ("LNDS", "Landslide"),
    ("LTNG", "Lightning"),
    ("SWND", "Strong Wind"),
    ("TRND", "Tornado"),
    ("TSUN", "Tsunami"),
    ("VLCN", "Volcanic Activity"),
    ("WFIR", "Wildfire"),
    ("WNTW", "Winter Weather"),
]

# HUD FY2027 reevaluation requests: areas where HUD says FY2026 FMRs remain in effect
# as of October 1, 2026 (HUD, Reevaluation Requests for FY 2027 Fair Market Rents).
REEVAL_AREA_SUBSTRINGS = [
    "Davenport-Moline-Rock Island",
    "Erie, PA MSA",
    "Madison, WI HUD Metro FMR Area",
    "Merrimack County, NH",
    "Milwaukee-Waukesha, WI MSA",
    "Oxnard-Thousand Oaks-Ventura",
    "Pinehurst-Southern Pines",
    "Portsmouth-Rochester",
    "San Luis Obispo-Paso Robles",
    "San Jose-Sunnyvale-Santa Clara",
    "Santa Ana-Anaheim-Irvine",
    "Santa Maria-Santa Barbara",
]

RATING_ORDER = {"Very Low": 0, "Relatively Low": 1, "Relatively Moderate": 2,
                "Relatively High": 3, "Very High": 4}


def slugify(text: str) -> str:
    text = text.replace("ñ", "n").replace("Ñ", "N")
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text)
    return text.strip("-").lower()


def load_hud_xlsx(path: str, patch_props: bool = False):
    import openpyxl
    if patch_props:
        zin = zipfile.ZipFile(path)
        buf = io.BytesIO()
        zout = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("docProps/") and item.filename.endswith(".xml"):
                txt = data.decode("utf-8")
                # HUD's FY2026 revised workbook has a malformed timestamp: "2026- 2-19T18:17:31Z"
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
    rows = [dict(zip(header, r)) for r in it if r[0] is not None]
    return header, rows


def hud_rows_to_counties(rows, pop_field, valid_fips=None):
    """Aggregate HUD county/town rows to county-equivalents keyed by 5-digit FIPS.

    HUD's file has one row per county outside New England and one row per town in the six
    New England states. A handful of New England counties span more than one HUD FMR area;
    for those the "primary" area is the one covering the largest share of the county's
    population (sum of HUD's own pop column). No values are averaged or estimated.

    HUD's FY2027 and FY2026 files carry one non-county artifact row: a second "Sullivan part"
    row (FIPS 29056, town "Sullivan city part of Crawford County") that does not correspond
    to Sullivan County, MO (FIPS 29211, which has its own row). Rows whose 5-digit code is
    not a real county-equivalent in FEMA's county list are dropped and reported.
    """
    by_county = defaultdict(list)
    excluded = []
    for r in rows:
        st = r["stusps"]
        if st in TERRITORIES:
            continue
        fips5 = str(r["fips"])[:5]
        if valid_fips is not None and fips5 not in valid_fips:
            excluded.append((fips5, r["countyname"], r["county_town_name"], r["hud_area_name"], r[pop_field]))
            continue
        by_county[fips5].append(r)
    if excluded:
        print("  dropped non-county HUD rows:", excluded)

    out = {}
    for fips5, rs in by_county.items():
        areas = {}
        for r in rs:
            key = r["hud_area_name"]
            a = areas.setdefault(key, {
                "name": key,
                "code": r["hud_area_code"],
                "metro": bool(r["metro"]),
                "pop": 0,
                "fmr": None,
                "towns": 0,
            })
            a["pop"] += int(r[pop_field] or 0)
            a["towns"] += 1
            vals = [r["fmr_0"], r["fmr_1"], r["fmr_2"], r["fmr_3"], r["fmr_4"]]
            if any(v is None for v in vals):
                raise ValueError("Missing FMR value for %s" % fips5)
            a["fmr"] = [int(v) for v in vals]
            a["county_name_hud"] = r["countyname"]
        # primary area: largest population, then most rows, then name
        primary = sorted(areas.values(), key=lambda a: (-a["pop"], -a["towns"], a["name"]))[0]
        out[fips5] = {
            "fips": fips5,
            "state_abbr": rs[0]["stusps"],
            "state_fips": str(rs[0]["state"]).zfill(2),
            "hud_county_name": rs[0]["countyname"],
            "areas": sorted(areas.values(), key=lambda a: (-a["pop"], a["name"])),
            "primary": primary,
            "pop": sum(a["pop"] for a in areas.values()),
            "rows": len(rs),
            "n_areas": len(areas),
        }
    return out


def parse_float(s):
    s = (s or "").strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def load_nri():
    rows = list(csv.DictReader(open(NRI_CSV, newline="", encoding="utf-8-sig")))
    out = {}
    for r in rows:
        st = r["STATEABBRV"]
        if st in TERRITORIES:
            continue
        fips = r["STCOFIPS"].strip()
        county = r["COUNTY"].strip()
        ctype = r["COUNTYTYPE"].strip()
        display = county if (not ctype or county.endswith(ctype)) else f"{county} {ctype}"
        hazards = {}
        for code, _ in HAZARDS:
            rating = (r[f"{code}_RISKR"] or "").strip()
            score = parse_float(r[f"{code}_RISKS"])
            if score is None or rating in ("", "Not Applicable", "Insufficient Data"):
                hazards[code] = {"status": rating or ("Insufficient Data" if score is None else "")}
            else:
                hazards[code] = {
                    "score": score,
                    "rating": rating,
                    "eal": parse_float(r[f"{code}_EALT"]),
                    "freq": parse_float(r[f"{code}_AFREQ"]),
                    "events": parse_float(r[f"{code}_EVNTS"]),
                }
        out[fips] = {
            "fips": fips,
            "state": st,
            "state_name": r["STATE"].strip(),
            "state_fips": r["STATEFIPS"].strip().zfill(2),
            "county": county,
            "county_type": ctype,
            "display_name": display,
            "nri_id": r["NRI_ID"].strip(),
            "population": int(float(r["POPULATION"])),
            "build_value": parse_float(r["BUILDVALUE"]),
            "agri_value": parse_float(r["AGRIVALUE"]),
            "area": parse_float(r["AREA"]),
            "risk_value": parse_float(r["RISK_VALUE"]),
            "risk_score": parse_float(r["RISK_SCORE"]),
            "risk_rating": r["RISK_RATNG"].strip(),
            "risk_pctl": parse_float(r["RISK_SPCTL"]),
            "eal_total": parse_float(r["EAL_VALT"]),
            "eal_building": parse_float(r["EAL_VALB"]),
            "eal_population": parse_float(r["EAL_VALP"]),
            "eal_population_pe": parse_float(r["EAL_VALPE"]),
            "eal_agriculture": parse_float(r["EAL_VALA"]),
            "eal_score": parse_float(r["EAL_SCORE"]),
            "eal_rating": r["EAL_RATNG"].strip(),
            "eal_pctl": parse_float(r["EAL_SPCTL"]),
            "sovi_score": parse_float(r["SOVI_SCORE"]),
            "sovi_rating": r["SOVI_RATNG"].strip(),
            "sovi_pctl": parse_float(r["SOVI_SPCTL"]),
            "resl_score": parse_float(r["RESL_SCORE"]),
            "resl_rating": r["RESL_RATNG"].strip(),
            "resl_pctl": parse_float(r["RESL_SPCTL"]),
            "hazards": hazards,
        }
    return out


def pct_change(new, old):
    if old in (None, 0) or new is None:
        return None
    return round((new - old) / old * 100.0, 1)


def median(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def main():
    print("Loading HUD FY2027 ...")
    _, rows27 = load_hud_xlsx(HUD_27)
    print("Loading HUD FY2026 (revised) ...")
    _, rows26 = load_hud_xlsx(HUD_26, patch_props=True)
    print("Loading FEMA NRI ...")
    nri = load_nri()
    print("HUD FY27 rows: %d, FY26 rows: %d, NRI counties (50+DC): %d" % (len(rows27), len(rows26), len(nri)))

    valid_fips = set(nri.keys())
    h27 = hud_rows_to_counties(rows27, "pop2024", valid_fips)
    h26 = hud_rows_to_counties(rows26, "pop2023", valid_fips)
    print("HUD FY27 county-equivalents: %d; FY26: %d" % (len(h27), len(h26)))

    # Data-quality assertions: HUD and NRI must match exactly on 5-digit county FIPS.
    extra_hud = sorted(set(h27) - set(nri))
    missing_hud = sorted(set(nri) - set(h27))
    if extra_hud or missing_hud:
        raise SystemExit("HUD/NRI FIPS mismatch: HUD-only=%s NRI-only=%s" % (extra_hud, missing_hud))
    print("Matched counties (HUD x NRI, exact FIPS): %d" % len(nri))

    # Build counties
    counties = []
    for fips, n in nri.items():
        h = h27[fips]
        p = h["primary"]
        hprev = h26[fips]
        # match same HUD area for FY2026 comparison; fall back to FY2026 primary
        prev_area = next((a for a in hprev["areas"] if a["name"] == p["name"]), None)
        if prev_area is None:
            prev_area = hprev["primary"]
        fmr = p["fmr"]
        fmr26 = prev_area["fmr"]
        yoy = [pct_change(fmr[i], fmr26[i]) for i in range(5)]
        reeval_areas = sorted({a["name"] for a in h["areas"]
                               if any(s.lower() in a["name"].lower() for s in REEVAL_AREA_SUBSTRINGS)})
        reeval = bool(reeval_areas)
        state_slug = slugify(n["state_name"])
        county_full = n["display_name"]
        slug = "%s-%s" % (n["state"].lower(), slugify(county_full))
        c = {
            "fips": fips,
            "name": county_full,
            "county": n["county"],
            "county_type": n["county_type"],
            "state": n["state"],
            "state_name": n["state_name"],
            "state_slug": state_slug,
            "state_fips": n["state_fips"],
            "slug": slug,
            "fmr": fmr,
            "fmr26": fmr26,
            "yoy": yoy,
            "pop2024": h["pop"],
            "pop_nri": n["population"],
            "hud_area": p["name"],
            "hud_area_code": p["code"],
            "metro": p["metro"],
            "hud_areas": [
                {"name": a["name"], "code": a["code"], "metro": a["metro"], "pop": a["pop"],
                 "towns": a["towns"], "fmr": a["fmr"]} for a in h["areas"]
            ],
            "n_areas": h["n_areas"],
            "reeval": reeval,
            "reeval_areas": reeval_areas,
            "nri": {
                "nri_id": n["nri_id"],
                "population": n["population"],
                "build_value": n["build_value"],
                "agri_value": n["agri_value"],
                "area_sqmi": n["area"],
                "risk_score": n["risk_score"],
                "risk_rating": n["risk_rating"],
                "risk_pctl": n["risk_pctl"],
                "eal_total": n["eal_total"],
                "eal_building": n["eal_building"],
                "eal_population": n["eal_population"],
                "eal_population_pe": n["eal_population_pe"],
                "eal_agriculture": n["eal_agriculture"],
                "eal_score": n["eal_score"],
                "eal_rating": n["eal_rating"],
                "eal_pctl": n["eal_pctl"],
                "sovi_score": n["sovi_score"],
                "sovi_rating": n["sovi_rating"],
                "sovi_pctl": n["sovi_pctl"],
                "resl_score": n["resl_score"],
                "resl_rating": n["resl_rating"],
                "resl_pctl": n["resl_pctl"],
            },
            "hazards": n["hazards"],
        }
        counties.append(c)

    counties.sort(key=lambda c: (c["state_name"], c["name"].lower()))

    # ---------- national statistics ----------
    n_c = len(counties)
    nat_fmr_median = [round(median([c["fmr"][i] for c in counties])) for i in range(5)]
    nat_fmr_mean = [round(mean([c["fmr"][i] for c in counties])) for i in range(5)]
    nat_fmr26_median = [round(median([c["fmr26"][i] for c in counties])) for i in range(5)]
    nat_risk_median = round(median([c["nri"]["risk_score"] for c in counties]), 1)
    nat_risk_mean = round(mean([c["nri"]["risk_score"] for c in counties]), 1)
    nat_eal_total = sum(c["nri"]["eal_total"] for c in counties)
    nat_pop = sum(c["pop2024"] for c in counties)
    nat_rating_counts = dict(Counter(c["nri"]["risk_rating"] for c in counties))

    # rent percentile (share of counties with a lower 2BR FMR) via bisect
    import bisect
    fmr2_sorted = sorted(c["fmr"][2] for c in counties)

    def rent_pctl(v):
        lo = bisect.bisect_left(fmr2_sorted, v)
        return round(lo / (n_c - 1) * 100.0, 1)

    # ---------- state grouping ----------
    by_state = defaultdict(list)
    for c in counties:
        by_state[c["state"]].append(c)

    state_names = {}
    for c in counties:
        state_names[c["state"]] = c["state_name"]

    # state ranks
    for st, cs in by_state.items():
        cs_sorted_rent = sorted(cs, key=lambda c: (-c["fmr"][2], c["name"]))
        for i, c in enumerate(cs_sorted_rent, 1):
            c["rank_state_rent2"] = i
        cs_sorted_risk = sorted(cs, key=lambda c: (-c["nri"]["risk_score"], c["name"]))
        for i, c in enumerate(cs_sorted_risk, 1):
            c["rank_state_risk"] = i
    for c in counties:
        c["rent_pctl_nat"] = rent_pctl(c["fmr"][2])
        c["state_n"] = len(by_state[c["state"]])

    # ---------- featured county selection (150 static detail pages) ----------
    # Rule: every state (and DC) gets its most populous county, its county with the highest
    # NRI expected annual loss per resident (EAL total / NRI population), and its highest
    # 2-bedroom FY2027 FMR county; remaining slots are filled by population (2024).
    featured = set()
    for st, cs in by_state.items():
        top_pop = max(cs, key=lambda c: (c["pop2024"], c["name"]))["fips"]
        featured.add(top_pop)
        top_ealpc = max(cs, key=lambda c: (c["nri"]["eal_total"] / max(c["nri"]["population"], 1), c["name"]))["fips"]
        featured.add(top_ealpc)
        top_rent = max(cs, key=lambda c: (c["fmr"][2], c["name"]))["fips"]
        featured.add(top_rent)
    target = 150
    rest = sorted([c for c in counties if c["fips"] not in featured],
                  key=lambda c: (-c["pop2024"], c["state"], c["name"]))
    for c in rest:
        if len(featured) >= target:
            break
        featured.add(c["fips"])
    for c in counties:
        c["featured"] = c["fips"] in featured
        c["page"] = ("counties/%s.html" % c["slug"]) if c["featured"] else ("states/%s.html#c%s" % (c["state_slug"], c["fips"]))
    print("Featured county pages: %d" % sum(1 for c in counties if c["featured"]))
    fc_by_state = Counter(c["state"] for c in counties if c["featured"])
    print("Featured per state min/max:", min(fc_by_state.values()), max(fc_by_state.values()))

    # ---------- state records ----------
    states = []
    for st in sorted(by_state, key=lambda s: state_names[s]):
        cs = by_state[st]
        n = len(cs)
        fmr_med = [round(median([c["fmr"][i] for c in cs])) for i in range(5)]
        fmr_mean = [round(mean([c["fmr"][i] for c in cs])) for i in range(5)]
        fmr26_med = [round(median([c["fmr26"][i] for c in cs])) for i in range(5)]
        yoy_med = [pct_change(fmr_med[i], fmr26_med[i]) for i in range(5)]
        top_rent = sorted(cs, key=lambda c: (-c["fmr"][2], c["name"]))[:5]
        low_rent = sorted(cs, key=lambda c: (c["fmr"][2], c["name"]))[:5]
        top_risk = sorted(cs, key=lambda c: (-c["nri"]["risk_score"], c["name"]))[:10]
        top_yoy = sorted([c for c in cs if c["yoy"][2] is not None],
                         key=lambda c: (-c["yoy"][2], c["name"]))[:5]
        low_yoy = sorted([c for c in cs if c["yoy"][2] is not None],
                         key=lambda c: (c["yoy"][2], c["name"]))[:5]
        rating_counts = dict(Counter(c["nri"]["risk_rating"] for c in cs))
        high_risk_n = sum(1 for c in cs if RATING_ORDER.get(c["nri"]["risk_rating"], -1) >= 3)
        hazard_stats = []
        for code, hname in HAZARDS:
            applicable = [c for c in cs if "score" in c["hazards"][code]]
            if not applicable:
                continue
            top_c = max(applicable, key=lambda c: (c["hazards"][code]["score"], c["name"]))
            hi = sum(1 for c in applicable if RATING_ORDER.get(c["hazards"][code]["rating"], -1) >= 3)
            hazard_stats.append({
                "code": code, "name": hname,
                "applicable": len(applicable),
                "mean_score": round(mean([c["hazards"][code]["score"] for c in applicable]), 1),
                "high_count": hi,
                "top_county": top_c["name"],
                "top_fips": top_c["fips"],
                "top_page": top_c["page"],
                "top_score": round(top_c["hazards"][code]["score"], 1),
                "top_rating": top_c["hazards"][code]["rating"],
                "top_eal": top_c["hazards"][code].get("eal"),
            })
        hazard_stats.sort(key=lambda h: (-h["mean_score"], h["name"]))
        states.append({
            "abbr": st,
            "name": state_names[st],
            "slug": slugify(state_names[st]),
            "fips": cs[0]["state_fips"],
            "n_counties": n,
            "population": sum(c["pop2024"] for c in cs),
            "featured": sorted([c["fips"] for c in cs if c["featured"]]),
            "fmr_median": fmr_med,
            "fmr_mean": fmr_mean,
            "fmr26_median": fmr26_med,
            "yoy_median": yoy_med,
            "rent_mean": round(mean([c["fmr"][2] for c in cs])),
            "rent_min": {"value": min(c["fmr"][2] for c in cs),
                         "county": min(cs, key=lambda c: (c["fmr"][2], c["name"]))["name"],
                         "fips": min(cs, key=lambda c: (c["fmr"][2], c["name"]))["fips"]},
            "rent_max": {"value": max(c["fmr"][2] for c in cs),
                         "county": max(cs, key=lambda c: (c["fmr"][2], c["name"]))["name"],
                         "fips": max(cs, key=lambda c: (c["fmr"][2], c["name"]))["fips"]},
            "risk_mean": round(mean([c["nri"]["risk_score"] for c in cs]), 1),
            "risk_median": round(median([c["nri"]["risk_score"] for c in cs]), 1),
            "risk_max": {"value": round(max(c["nri"]["risk_score"] for c in cs), 1),
                         "county": max(cs, key=lambda c: (c["nri"]["risk_score"], c["name"]))["name"],
                         "fips": max(cs, key=lambda c: (c["nri"]["risk_score"], c["name"]))["fips"]},
            "rating_counts": rating_counts,
            "high_risk_n": high_risk_n,
            "eal_total": sum(c["nri"]["eal_total"] for c in cs),
            "hazards": hazard_stats,
            "top_rent": [c["fips"] for c in top_rent],
            "low_rent": [c["fips"] for c in low_rent],
            "top_risk": [c["fips"] for c in top_risk],
            "top_yoy": [c["fips"] for c in top_yoy],
            "low_yoy": [c["fips"] for c in low_yoy],
            "n_reeval": sum(1 for c in cs if c["reeval"]),
            "term_note": (
                "county-equivalent" if st == "DC" else
                "parishes" if st == "LA" else
                "boroughs, census areas and municipalities" if st == "AK" else
                "planning regions (Connecticut's county-equivalents since 2022)" if st == "CT" else
                "counties, including independent cities" if st == "VA" else
                "counties"
            ),
        })

    meta = {
        "build_date": BUILD_DATE,
        "site_url": SITE_URL,
        "fmr_year": "FY2027",
        "fmr_effective": "October 1, 2026",
        "fmr_notice": "91 FR 56156 (September 1, 2026)",
        "fmr_file": "FY27_FMRs.xlsx",
        "fmr_url": HUD_27_URL,
        "fmr_page": HUD_PAGE,
        "fmr_rows": len(rows27),
        "fmr_county_rows_total": len(h27),
        "prev_fmr_year": "FY2026",
        "prev_fmr_file": "FY26_FMRs_revised.xlsx",
        "prev_fmr_url": HUD_26_URL,
        "prev_fmr_note": "revised May 21, 2026 (91 FR 21301)",
        "nri_version": "December 2025 (v1.20)",
        "nri_url": NRI_URL,
        "nri_page": NRI_PAGE,
        "reeval_url": REEVAL_URL,
        "counties": n_c,
        "states": len(states),
        "featured_counties": sum(1 for c in counties if c["featured"]),
        "featured_rule": "Per state: most populous county, highest NRI expected annual loss per resident, highest 2-bedroom FMR; remaining places filled by population (2024) to 150.",
        "hazards": [{"code": c, "name": n} for c, n in HAZARDS],
        "national": {
            "fmr_median": nat_fmr_median,
            "fmr_mean": nat_fmr_mean,
            "fmr26_median": nat_fmr26_median,
            "yoy_median": [pct_change(nat_fmr_median[i], nat_fmr26_median[i]) for i in range(5)],
            "risk_median": nat_risk_median,
            "risk_mean": nat_risk_mean,
            "eal_total": nat_eal_total,
            "population": nat_pop,
            "rating_counts": nat_rating_counts,
            "rent_pctl": "share of the 3,144 county FMRs below the county's 2-bedroom FMR",
        },
        "counties_multi_area": sorted([c["fips"] for c in counties if c["n_areas"] > 1]),
        "counties_reeval": sorted([c["fips"] for c in counties if c["reeval"]]),
        "county_names_reeval": sorted([c["name"] + ", " + c["state"] for c in counties if c["reeval"]]),
        "sources": {
            "hud_fmr_2027": {"file": "FY27_FMRs.xlsx", "url": HUD_27_URL, "rows": len(rows27), "effective": "October 1, 2026"},
            "hud_fmr_2026_revised": {"file": "FY26_FMRs_revised.xlsx", "url": HUD_26_URL, "rows": len(rows26), "effective": "May 21, 2026"},
            "fema_nri_counties": {"file": "NRI_Table_Counties.csv (from NRI_Table_Counties.zip)", "url": NRI_URL, "version": "v1.20, December 2025", "rows_total": 3232, "rows_50dc": len(nri)},
        },
    }

    out = {"meta": meta, "states": states, "counties": counties}
    path = os.path.join(BUILD, "dataset.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("Wrote", path, "%.1f MB" % (os.path.getsize(path) / 1e6))

    # quick console summary for the log
    print("National FY2027 county median FMR 0-4BR:", nat_fmr_median)
    print("National FY2026 median FMR 0-4BR:", nat_fmr26_median)
    print("National risk score mean/median:", nat_risk_mean, nat_risk_median)
    print("Rating counts:", nat_rating_counts)
    print("Multi-area counties:", len(meta["counties_multi_area"]), "reeval counties:", len(meta["counties_reeval"]))
    print("Featured:", meta["featured_counties"])


if __name__ == "__main__":
    main()
