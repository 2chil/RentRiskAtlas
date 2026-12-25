#!/usr/bin/env python3
"""RentRiskAtlas — static site builder.

Reads build/dataset.json (produced by scripts/build_data.py) and writes every page,
the county search index shards, sitemap, robots.txt and static assets into the repo root.

Usage:
    python3 scripts/build_data.py && python3 scripts/build_site.py
"""
import datetime
import html
import itertools
import json
import os
import re
import shutil
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build")
DATA_DIR = os.path.join(ROOT, "data")
STATIC_DIR = os.path.join(ROOT, "scripts", "static")
STATES_DIR = os.path.join(ROOT, "states")
COUNTIES_DIR = os.path.join(ROOT, "counties")
ASSETS_DIR = os.path.join(ROOT, "assets")

with open(os.path.join(BUILD, "dataset.json"), encoding="utf-8") as fh:
    D = json.load(fh)

META = D["meta"]
STATES = D["states"]
COUNTIES = D["counties"]
NAT = META["national"]

SITE_URL = META["site_url"]  # https://2chil.github.io/RentRiskAtlas/
BUILD_DATE = META["build_date"]
BUILD_DATE_HUMAN = datetime.date.fromisoformat(BUILD_DATE).strftime("%B %d, %Y").replace(" 0", " ")
FMR_YEAR = META["fmr_year"]
PREV_FMR_YEAR = META["prev_fmr_year"]
NRI_VERSION = META["nri_version"]
HAZ_NAME = {h["code"]: h["name"] for h in META["hazards"]}
RATING_ORDER = {"Very Low": 0, "Relatively Low": 1, "Relatively Moderate": 2, "Relatively High": 3, "Very High": 4}
RATINGS_DESC = ["Very High", "Relatively High", "Relatively Moderate", "Relatively Low", "Very Low"]

BY_FIPS = {c["fips"]: c for c in COUNTIES}
BY_STATE = defaultdict(list)
for c in COUNTIES:
    BY_STATE[c["state"]].append(c)
STATE_BY_ABBR = {s["abbr"]: s for s in STATES}
STATES_BY_NAME = sorted(STATES, key=lambda s: s["name"])

# Hazard-specific renter / insurance guidance (generic, factual; not legal advice)
HAZARD_TIPS = {
    "IFLD": ("Flood (inland)",
             "Standard renters policies usually exclude flood damage. Check the property's flood zone on FEMA's Flood Map Service Center and ask the landlord or an agent about separate flood insurance (NFIP or private).",
             "https://www.floodsmart.gov/", "flood insurance (FloodSmart)"),
    "CFLD": ("Coastal flooding",
             "Coastal storm surge and tidal flooding are usually excluded from standard renters policies. Ask about separate flood cover and the address's evacuation zone.",
             "https://www.floodsmart.gov/", "flood insurance (FloodSmart)"),
    "HRCN": ("Hurricane",
             "Ask about windstorm or named-storm deductibles, window protection and the evacuation zone for the address.",
             "https://www.ready.gov/hurricanes", "Ready.gov hurricanes"),
    "WFIR": ("Wildfire",
             "Check whether the renters policy covers wildfire and smoke damage, and ask about defensible space, water supply and evacuation routes.",
             "https://www.ready.gov/wildfires", "Ready.gov wildfires"),
    "ERQK": ("Earthquake",
             "Standard renters policies typically exclude earthquake damage. Ask about separate earthquake coverage and whether the building has been retrofitted.",
             "https://www.ready.gov/earthquakes", "Ready.gov earthquakes"),
    "TRND": ("Tornado",
             "Ask where the building's safe room or lowest interior shelter is, and how weather alerts reach residents.",
             "https://www.ready.gov/tornadoes", "Ready.gov tornadoes"),
    "HWAV": ("Heat wave",
             "Ask about cooling, window coverings and how summer utility bills run — HUD's gross FMR benchmark includes tenant-paid utilities.",
             "https://www.ready.gov/heat", "Ready.gov heat"),
    "WNTW": ("Winter weather",
             "Ask who is responsible for snow and ice removal, heating, and preventing frozen pipes.",
             "https://www.ready.gov/winter-weather", "Ready.gov winter weather"),
    "ISTM": ("Ice storms",
             "Ask about power-outage plans, heating backup, and who clears ice from steps and walkways.",
             "https://www.ready.gov/winter-weather", "Ready.gov winter weather"),
    "DRGT": ("Drought",
             "Ask about local water restrictions and whether utilities include watering or water surcharges.",
             "https://www.drought.gov/", "drought.gov"),
    "SWND": ("Strong wind",
             "Ask about the condition of roofing, trees and exterior structures, and what the renters policy covers for wind damage.", None, None),
    "LNDS": ("Landslide",
             "Ask about slope stability, drainage and any past land movement near the property.", None, None),
    "HAIL": ("Hail",
             "Ask about roof and window condition and the deductible for hail damage.", None, None),
    "LTNG": ("Lightning",
             "Ask about surge protection and whether the policy covers electrical damage.", None, None),
    "CWAV": ("Cold wave",
             "Ask about heating reliability and pipe insulation.", None, None),
    "TSUN": ("Tsunami",
             "Ask about the tsunami evacuation zone and routes for the address.",
             "https://www.ready.gov/tsunamis", "Ready.gov tsunamis"),
    "VLCN": ("Volcanic activity",
             "Ask about the county's volcanic hazard zones and emergency plans.",
             "https://www.usgs.gov/programs/VHP", "USGS Volcano Hazards"),
    "AVLN": ("Avalanche",
             "Ask about avalanche exposure and road closures near the property.", None, None),
}

LOGO_SVG = (
    '<svg viewBox="0 0 64 64" aria-hidden="true" focusable="false" width="34" height="34">'
    '<rect width="64" height="64" rx="14" fill="#0b3b5c"/>'
    '<path d="M11 32 32 13l21 19" stroke="#ffffff" stroke-width="4.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    '<rect x="18" y="35" width="7" height="16" rx="1.5" fill="#7dd3fc"/>'
    '<rect x="28.5" y="28" width="7" height="23" rx="1.5" fill="#ffffff"/>'
    '<rect x="39" y="38" width="7" height="13" rx="1.5" fill="#fbbf24"/>'
    '</svg>'
)

# --------------------------------------------------------------------------- helpers


def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def money(n):
    return "${:,}".format(int(round(float(n))))


def eal_compact(n):
    n = float(n or 0)
    if n >= 1e9:
        return "${:.2f}B".format(n / 1e9)
    if n >= 1e6:
        return "${:.1f}M".format(n / 1e6)
    if n >= 1e3:
        return "${:,.0f}K".format(n / 1e3)
    return "${:,.0f}".format(n)


def eal_exact(n):
    return "${:,.0f}".format(float(n or 0))


def num1(x):
    return "{:.1f}".format(float(x))


def signed_pct(v):
    if v is None:
        return "—"
    if abs(v) < 0.05:
        return "0.0%"
    return ("+" if v > 0 else "−") + "{:.1f}%".format(abs(v))


def delta_html(v):
    if v is None:
        return '<span class="delta-flat">n/a</span>'
    cls = "delta-up" if v > 0.05 else ("delta-down" if v < -0.05 else "delta-flat")
    return '<span class="{}">{}</span>'.format(cls, signed_pct(v))


def rel_phrase(v):
    """'12.3% above' / '4.1% below' / 'equal to'"""
    if abs(v) < 0.05:
        return "equal to"
    return "{:.1f}% {}".format(abs(v), "above" if v > 0 else "below")


def rating_slug(r):
    return re.sub(r"[^a-z0-9]+", "-", (r or "na").lower()).strip("-")


def badge(rating):
    if not rating:
        return '<span class="badge na">—</span>'
    return '<span class="badge {}">{}</span>'.format(rating_slug(rating), esc(rating))


def ordinal(n):
    n = int(n)
    if 10 <= n % 100 <= 20:
        return "{}th".format(n)
    return "{}{}".format(n, {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def jsonld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def pct_change(new, old):
    if old in (None, 0):
        return None
    return (new - old) / old * 100.0


TITLE_ISSUES = []


def fit_title(cands, label):
    for t in cands:
        if 55 <= len(t) <= 65:
            return t
    TITLE_ISSUES.append((label, [(len(t), t) for t in cands]))
    # prefer a candidate inside the conventional range; otherwise the closest to it
    return min(cands, key=lambda t: min(abs(len(t) - 55), abs(len(t) - 65), 0 if 55 <= len(t) <= 65 else 99))


DESC_ISSUES = []


def fit_desc(cands, label):
    for t in cands:
        if 140 <= len(t) <= 160:
            return t
    DESC_ISSUES.append((label, [(len(t), t) for t in cands[:4]]))
    return min(cands, key=lambda t: abs(len(t) - 150))


def county_title(c):
    n, st = c["name"], c["state"]
    return fit_title([
        "{}, {} Rent & Hazard Risk (FY2027) | RentRiskAtlas".format(n, st),
        "{}, {} Rent & Disaster Risk (FY2027) | RentRiskAtlas".format(n, st),
        "{}, {} Rent and Hazard Risk (FY2027) | RentRiskAtlas".format(n, st),
        "{}, {} Rent & Hazard Risk | RentRiskAtlas".format(n, st),
        "{} Rent & Hazard Risk (FY2027) | RentRiskAtlas".format(n),
        "{}, {} Rent & Risk Data (FY2027) | RentRiskAtlas".format(n, st),
        "{}, {} Rent & Risk | RentRiskAtlas".format(n, st),
        "{}, {} Rent Risk Data | RentRiskAtlas".format(n, st),
        "{}, {} Rent & Risk Report | RentRiskAtlas".format(n, st),
        "{}, {} Rent Data | RentRiskAtlas".format(n, st),
    ], "county:" + n)


def county_desc(c):
    n, st, sn = c["name"], c["state"], c["state_name"]
    cands = []
    for p, s, b in itertools.product(
        ["FY2027 rent & hazard risk for ", "FY2027 HUD rent & FEMA risk for ", "Rent & hazard risk for "],
        ["{}, {}".format(n, st), "{}, {}".format(n, sn), n],
        [
            ": 0–4BR Fair Market Rents, expected annual loss and 18 FEMA hazard ratings.",
            ": 0–4BR HUD Fair Market Rents, FEMA National Risk Index score, expected annual loss and 18 hazard ratings.",
            ": HUD FY2027 Fair Market Rents for 0–4 bedrooms, FEMA National Risk Index score, expected annual loss and 18 hazard ratings.",
            " — HUD FY2027 0–4BR rents, FEMA risk score and 18 hazard ratings.",
            " with FY2027 HUD 0–4BR rents, FEMA risk score, expected annual loss and 18 hazard ratings.",
            " — FY2027 HUD 0–4 bedroom rents and FEMA National Risk Index hazard data.",
            " — FY2027 HUD Fair Market Rents and FEMA National Risk Index hazard data.",
        ],
    ):
        cands.append(p + s + b)
    for b in [
        ": 0–4BR Fair Market Rents, expected annual loss and 18 FEMA hazard ratings.",
        ": 0–4BR HUD Fair Market Rents, FEMA National Risk Index score, expected annual loss and 18 hazard ratings.",
        " — HUD FY2027 0–4BR rents, FEMA risk score and 18 hazard ratings.",
        " — FY2027 HUD 0–4 bedroom rents and FEMA National Risk Index hazard data.",
    ]:
        cands.append("{}, {}{}".format(n, st, b))
    return fit_desc(cands, "county-desc:" + n)


def state_title(s):
    return fit_title([
        "{} Rent & Natural Hazard Risk by County | RentRiskAtlas".format(s["name"]),
        "{} Rent & Hazard Risk by County (FY2027) | RentRiskAtlas".format(s["name"]),
        "{} Rent & Hazard Risk by County | RentRiskAtlas".format(s["name"]),
    ], "state:" + s["name"])


def state_desc(s):
    n, k, t = s["name"], s["n_counties"], s["term_note"]
    units = ["county-equivalents", "counties"]
    cands = []
    for u in units:
        for kw in ["rent & natural hazard risk", "rent and hazard risk", "rent & hazard risk", "rent and disaster risk"]:
            cands += [
                "{} {} by county: FY2027 HUD Fair Market Rents (0–4BR) and FEMA National Risk Index scores for all {} {}, with rankings and comparisons.".format(n, kw, k, u),
                "{} {} by county: FY2027 HUD Fair Market Rents (0–4 bedrooms), FEMA National Risk Index scores and top hazard counties across all {} {}.".format(n, kw, k, u),
                "{} {} guide: FY2027 HUD Fair Market Rents (0–4BR) and FEMA National Risk Index scores for all {} {}, plus rankings, hazard leaders and a renter checklist.".format(n, kw, k, u),
                "{}: {} by county — FY2027 HUD Fair Market Rents (0–4BR) and FEMA National Risk Index scores for all {} {}.".format(n, kw, k, u),
                "{} county rent & hazard risk: FY2027 HUD Fair Market Rents (0–4BR) and FEMA National Risk Index scores for all {} {}, with rankings and comparisons.".format(n, k, u),
            ]
    # state-specific wording with term_note first
    for kw in ["rent & natural hazard risk", "rent and hazard risk", "rent & hazard risk"]:
        cands.insert(0, "{} {} by county: FY2027 HUD Fair Market Rents (0–4BR) and FEMA National Risk Index scores for all {} {}, with rankings and comparisons.".format(n, kw, k, t))
        cands.insert(1, "{} {} by county: FY2027 HUD Fair Market Rents (0–4 bedrooms), FEMA National Risk Index scores and top hazard counties across all {} {}.".format(n, kw, k, t))
    return fit_desc(cands, "state-desc:" + n)


def rel_prefix(depth):
    return "../" * depth


def home_href(rel):
    return rel if rel else "./"


# --------------------------------------------------------------------------- layout

def head_html(title, desc, path, rel, jsonld_blocks, og_type="website"):
    canonical = SITE_URL + path
    og_image = SITE_URL + "assets/og-image.png"
    blocks = "\n".join(jsonld(obj) for obj in jsonld_blocks)
    return (
        "<!doctype html>\n<html lang=\"en\">\n<head>\n"
        "<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'self'; script-src 'self' https://www.googletagmanager.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://www.google-analytics.com https://*.google-analytics.com https://www.googletagmanager.com; font-src 'self'; connect-src 'self' https://www.google-analytics.com https://analytics.google.com https://*.google-analytics.com https://www.googletagmanager.com; object-src 'none'; base-uri 'self'; form-action 'none'\">\n"
        "<script src=\"{rel}assets/ga-init.js\"></script>\n"
        "<title>{title}</title>\n"
        "<meta name=\"description\" content=\"{desc}\">\n"
        "<link rel=\"canonical\" href=\"{canonical}\">\n"
        "<meta name=\"robots\" content=\"index,follow,max-image-preview:large\">\n"
        "<meta name=\"theme-color\" content=\"#0b3b5c\">\n"
        "<meta property=\"og:type\" content=\"{og_type}\">\n"
        "<meta property=\"og:site_name\" content=\"RentRiskAtlas\">\n"
        "<meta property=\"og:title\" content=\"{title}\">\n"
        "<meta property=\"og:description\" content=\"{desc}\">\n"
        "<meta property=\"og:url\" content=\"{canonical}\">\n"
        "<meta property=\"og:image\" content=\"{og_image}\">\n"
        "<meta property=\"og:image:width\" content=\"1200\">\n"
        "<meta property=\"og:image:height\" content=\"630\">\n"
        "<meta name=\"twitter:card\" content=\"summary_large_image\">\n"
        "<link rel=\"icon\" href=\"{rel}assets/favicon.svg\" type=\"image/svg+xml\">\n"
        "<link rel=\"stylesheet\" href=\"{rel}assets/style.css\">\n"
        "{blocks}\n"
        "</head>\n"
    ).format(title=esc(title), desc=esc(desc), canonical=esc(canonical), og_type=og_type,
             og_image=og_image, rel=rel, blocks=blocks)


def header_html(rel, active):
    home = home_href(rel)

    def cur(key):
        return ' aria-current="page"' if active == key else ""

    return (
        '<a class="skip-link" href="#main">Skip to content</a>\n'
        '<header class="site-header">\n'
        '  <div class="container header-inner">\n'
        '    <a class="brand" href="{home}" aria-label="RentRiskAtlas home">\n'
        '      {logo}\n'
        '      <span><span class="brand-name">RentRiskAtlas</span><span class="brand-sub">US county rent &amp; hazard data</span></span>\n'
        '    </a>\n'
        '    <nav class="nav" aria-label="Primary">\n'
        '      <a href="{home}"{c_home}>Database</a>\n'
        '      <a href="{rel}states/"{c_states}>States</a>\n'
        '      <a href="{rel}counties/"{c_counties}>County profiles</a>\n'
        '      <a href="{rel}methodology.html"{c_method}>Methodology</a>\n'
        '      <a href="{rel}about.html"{c_about}>About</a>\n'
        '    </nav>\n'
        '  </div>\n'
        '</header>\n'
    ).format(home=home, logo=LOGO_SVG, rel=rel,
             c_home=cur("home"), c_states=cur("states"), c_counties=cur("counties"),
             c_method=cur("methodology"), c_about=cur("about"))


def footer_html(rel):
    home = home_href(rel)
    return (
        '<footer class="site-footer">\n'
        '  <div class="container">\n'
        '    <div class="footer-grid">\n'
        '      <div>\n'
        '        <div class="footer-brand">{logo} RentRiskAtlas</div>\n'
        '        <p>Independent, free US county database combining HUD Fair Market Rents with FEMA\'s National Risk Index — 3,144 counties in 50 states and DC.</p>\n'
        '        <p><a href="{home}">County database</a> · <a href="{rel}states/">All states</a> · <a href="{rel}counties/">County profiles</a></p>\n'
        '      </div>\n'
        '      <div>\n'
        '        <h2>Site</h2>\n'
        '        <ul>\n'
        '          <li><a href="{rel}about.html">About RentRiskAtlas</a></li>\n'
        '          <li><a href="{rel}methodology.html">Methodology &amp; sources</a></li>\n'
        '          <li><a href="{rel}privacy.html">Privacy policy</a></li>\n'
        '          <li><a href="{rel}terms.html">Terms &amp; disclaimer</a></li>\n'
        '          <li><a href="https://github.com/2chil/RentRiskAtlas" rel="noopener">Source &amp; build scripts (GitHub)</a></li>\n'
        '        </ul>\n'
        '      </div>\n'
        '      <div>\n'
        '        <h2>Official data</h2>\n'
        '        <ul>\n'
        '          <li><a href="{fmr_page}" rel="noopener">HUD Fair Market Rents (huduser.gov)</a></li>\n'
        '          <li><a href="{nri_page}" rel="noopener">FEMA National Risk Index</a></li>\n'
        '          <li><a href="{rel}methodology.html#sources">How the figures are used</a></li>\n'
        '          <li><a href="{rel}data/counties-full.json">Download dataset (JSON)</a></li>\n'
        '        </ul>\n'
        '      </div>\n'
        '      <div>\n'
        '        <h2>Related tools</h2>\n'
        '        <ul>\n'
        '          <li><a href="https://leaseorbit.runlocaltools.com/" rel="noopener">LeaseOrbit — state lease &amp; notice forms</a></li>\n'
        '          <li><a href="https://stormorbit.runlocaltools.com/" rel="noopener">StormOrbit — SWPPP &amp; stormwater logs</a></li>\n'
        '        </ul>\n'
        '      </div>\n'
        '    </div>\n'
        '    <div class="footer-legal">\n'
        '      <p><strong>RentRiskAtlas is an independent, non-governmental data project</strong> published for general information only. It is not affiliated with, endorsed by, or sponsored by the U.S. Department of Housing and Urban Development (HUD), the Federal Emergency Management Agency (FEMA), or any other government agency. Nothing on this site is legal, financial, insurance, or rental advice.</p>\n'
        '      <p>This product uses the Federal Emergency Management Agency\'s National Risk Index dataset but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency\'s website(s).</p>\n'
        '      <p>Data: HUD FY2027 Fair Market Rents (effective October 1, 2026; HUD file FY27_FMRs.xlsx) and FEMA National Risk Index v1.20 (December 2025; NRI_Table_Counties.csv). Retrieved {date}. Built {built}.</p>\n'
        '    </div>\n'
        '  </div>\n'
        '</footer>\n'
    ).format(home=home, rel=rel, logo=LOGO_SVG, fmr_page=META["fmr_page"], nri_page=META["nri_page"],
             date=BUILD_DATE_HUMAN, built=BUILD_DATE)


def layout(title, desc, path, depth, body, active=None, jsonld_blocks=None, body_scripts=""):
    rel = rel_prefix(depth)
    blocks = jsonld_blocks or []
    return (
        head_html(title, desc, path, rel, blocks)
        + "<body>\n"
        + header_html(rel, active)
        + '<main id="main">\n' + body + "\n</main>\n"
        + footer_html(rel)
        + '<script src="{rel}assets/consent.js" defer></script>\n'.format(rel=rel)
        + body_scripts
        + "\n</body>\n</html>\n"
    )


def breadcrumb_html(items, rel):
    """items: list of (label, href or None)."""
    parts = []
    for i, (label, href) in enumerate(items):
        if href is None:
            parts.append("<li><span aria-current=\"page\">{}</span></li>".format(esc(label)))
        else:
            parts.append('<li><a href="{}">{}</a></li>'.format(esc(href), esc(label)))
    return '<nav class="breadcrumb" aria-label="Breadcrumb"><div class="container"><ol>{}</ol></div></nav>\n'.format("".join(parts))


def breadcrumb_jsonld(items, path):
    lst = []
    for i, (label, href) in enumerate(items):
        url = SITE_URL + (href if href is not None else path)
        if href == "" or href is None and i == len(items) - 1:
            url = SITE_URL if href == "" else url
        lst.append({"@type": "ListItem", "position": i + 1, "name": label, "item": url})
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": lst}


def write(path_rel, content):
    full = os.path.join(ROOT, path_rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as fh:
        fh.write(content)


# --------------------------------------------------------------------------- shared fragments

FAQ_DISCLAIMER = "Not affiliated with HUD or FEMA."


def source_note_html(rel, extra=""):
    return (
        '<div class="callout">'
        '<strong>Sources:</strong> HUD, <a href="{fmr_url}" rel="noopener">{fmr_file}</a> — {fmr_year} Fair Market Rents, '
        'effective {fmr_eff} (<a href="{fmr_page}" rel="noopener">HUD USER Fair Market Rents</a>); '
        'FEMA, <a href="{nri_url}" rel="noopener">National Risk Index county table</a> — {nri_ver}. '
        'Retrieved {date}. {extra} See <a href="{rel}methodology.html">Methodology</a> for definitions, aggregation and limits. '
        'FEMA notice: this product uses FEMA\'s National Risk Index dataset but is not endorsed by FEMA.'
        '</div>'
    ).format(fmr_url=META["fmr_url"], fmr_file=esc(META["fmr_file"]), fmr_year=FMR_YEAR, fmr_eff=META["fmr_effective"],
             fmr_page=META["fmr_page"], nri_url=META["nri_url"], nri_ver=NRI_VERSION, date=BUILD_DATE_HUMAN,
             extra=extra, rel=rel)


def related_tools_html(rel):
    return (
        '<section class="section" aria-labelledby="tools-h">\n'
        '  <div class="container">\n'
        '    <h2 id="tools-h">Related tools from the same publisher</h2>\n'
        '    <p class="sub">External browser-based tools for US landlords and renters. Not affiliated with HUD or FEMA.</p>\n'
        '    <div class="grid grid-2">\n'
        '      <a class="card card-pad" href="https://leaseorbit.runlocaltools.com/" rel="noopener">\n'
        '        <h3>LeaseOrbit — state-aware lease &amp; notice forms →</h3>\n'
        '        <p class="muted" style="margin:0">Residential lease drafts and landlord notices (pay or quit, cure or quit, notice to vacate, entry) for all 50 states + DC — 100% in your browser.</p>\n'
        '      </a>\n'
        '      <a class="card card-pad" href="https://stormorbit.runlocaltools.com/" rel="noopener">\n'
        '        <h3>StormOrbit — SWPPP &amp; stormwater inspection logs →</h3>\n'
        '        <p class="muted" style="margin:0">Construction stormwater pollution prevention plans and inspection logs — 100% in your browser.</p>\n'
        '      </a>\n'
        '    </div>\n'
        '  </div>\n'
        '</section>\n'
    )


def ad_slot(name):
    # Empty ad container: AdSense is not included until the site is approved.
    # When approved, add the AdSense script to <head> and load units into these divs.
    return '<div class="ad-slot" data-ad-slot="{}" aria-hidden="true"></div>'.format(name)


# --------------------------------------------------------------------------- home page

SORT_OPTIONS = [
    ("pop:desc", "Population (largest first)"),
    ("r2:desc", "2BR FMR (highest first)"),
    ("r2:asc", "2BR FMR (lowest first)"),
    ("r1:desc", "1BR FMR (highest first)"),
    ("r3:desc", "3BR FMR (highest first)"),
    ("yoy:desc", "2BR change FY26→27 (largest increase)"),
    ("yoy:asc", "2BR change FY26→27 (largest decrease)"),
    ("risk:desc", "FEMA risk score (highest first)"),
    ("eal:desc", "Expected annual loss (highest first)"),
    ("name:asc", "County name (A–Z)"),
]


def rank_list_html(items, value_fn, sub_fn=None, show_rank=True):
    li = []
    for i, c in enumerate(items, 1):
        sub = sub_fn(c) if sub_fn else ""
        li.append(
            '<li><span class="rk">{}</span><span class="nm"><a href="{}">{}</a> <span class="st">{}</span></span>'
            '<span class="val">{}</span></li>'.format(
                i, esc(rel_root(c["page"])), esc(c["name"]), esc(sub), value_fn(c)
            )
        )
    return '<ol class="rank-list">{}</ol>'.format("".join(li))


def rel_root(path):
    """Path for a link written from the site root (used inside root-level pages)."""
    return path


def state_card_html(s):
    return (
        '<a class="state-card" href="states/{slug}.html">'
        '<span class="st-top"><span class="abbr">{abbr}</span><span>{name}</span></span>'
        '<span class="st-meta"><span>{n} {cword}</span><span>2BR median {med}</span><span>Risk avg {risk}</span></span>'
        '</a>'
    ).format(slug=s["slug"], abbr=esc(s["abbr"]), name=esc(s["name"]), n=s["n_counties"],
               cword=("county" if s["n_counties"] == 1 else "counties"),
               med=money(s["fmr_median"][2]), risk=num1(s["risk_mean"]))


def build_home():
    title = "US County Rent & Natural Hazard Risk Database | RentRiskAtlas"
    desc = "Search 3,144 US counties: FY2027 HUD Fair Market Rents (0–4BR), FEMA National Risk Index scores, expected annual loss and 18 hazard ratings. Free, no sign-up."
    assert 55 <= len(title) <= 65, (len(title), title)
    assert 140 <= len(desc) <= 160, (len(desc), desc)

    top_rent = sorted(COUNTIES, key=lambda c: (-c["fmr"][2], c["name"]))[:10]
    low_rent = sorted(COUNTIES, key=lambda c: (c["fmr"][2], c["name"]))[:10]
    top_risk = sorted(COUNTIES, key=lambda c: (-c["nri"]["risk_score"], c["name"]))[:10]
    top_yoy = sorted([c for c in COUNTIES if c["yoy"][2] is not None], key=lambda c: (-c["yoy"][2], c["name"]))[:10]

    body = []
    body.append(
        '<section class="hero">\n'
        '  <div class="container">\n'
        '    <h1>US County Rent &amp; Natural Hazard Risk Database</h1>\n'
        '    <p class="lead">Every county-level HUD Fair Market Rent and FEMA National Risk Index value for the 50 states and DC — in one searchable, comparable database built only from official federal files.</p>\n'
        '    <div class="stat-chips">\n'
        '      <span class="chip"><strong>{n:,}</strong> counties &amp; equivalents</span>\n'
        '      <span class="chip"><strong>51</strong> state &amp; DC hubs</span>\n'
        '      <span class="chip"><strong>18</strong> FEMA hazards</span>\n'
        '      <span class="chip"><strong>FY2027</strong> HUD FMR · effective Oct 1, 2026</span>\n'
        '      <span class="chip">FEMA NRI <strong>v1.20</strong> · Dec 2025</span>\n'
        '    </div>\n'
        '  </div>\n'
        '</section>\n'.format(n=META["counties"])
    )

    body.append('<div class="container">\n' + ad_slot("home-top") + '</div>\n')

    # ----- explorer
    sort_opts = "".join('<option value="{}"{}>{}</option>'.format(v, " selected" if v == "pop:desc" else "", esc(lbl))
                        for v, lbl in SORT_OPTIONS)
    explorer = (
        '<section class="section" aria-labelledby="explorer-h">\n'
        '  <div class="container">\n'
        '    <div class="card explorer" id="explorer">\n'
        '      <h2 id="explorer-h">Search, filter &amp; compare all {n:,} counties</h2>\n'
        '      <p class="hint">Type a county or state name (or a 5-digit FIPS code), filter by state, FEMA risk rating or rent range, then click a column heading to sort. Tick up to four counties to compare them side by side.</p>\n'
        '      <div class="controls">\n'
        '        <div class="field wide"><label for="ex-q">Search county or state</label>'
        '<input id="ex-q" type="search" placeholder="e.g. Los Angeles, Maricopa, Texas, 06037" autocomplete="off" spellcheck="false"></div>\n'
        '        <div class="field"><label for="ex-state">State</label><select id="ex-state"><option value="">All states &amp; DC</option></select></div>\n'
        '        <div class="field"><label for="ex-rating">FEMA risk rating</label><select id="ex-rating"><option value="">All ratings</option></select></div>\n'
        '        <div class="field"><label for="ex-sort">Sort by</label><select id="ex-sort">{sort_opts}</select></div>\n'
        '      </div>\n'
        '      <div class="controls-row2">\n'
        '        <div class="field"><label for="ex-min">2BR min ($)</label><input id="ex-min" type="number" inputmode="numeric" min="0" step="50" placeholder="e.g. 1000"></div>\n'
        '        <div class="field"><label for="ex-max">2BR max ($)</label><input id="ex-max" type="number" inputmode="numeric" min="0" step="50" placeholder="e.g. 2500"></div>\n'
        '        <button type="button" class="btn" id="ex-reset">Reset filters</button>\n'
        '      </div>\n'
        '      <div class="results-bar">\n'
        '        <div class="count" id="ex-status" role="status" aria-live="polite">Loading…</div>\n'
        '        <div class="active-filters" id="ex-active"></div>\n'
        '      </div>\n'
        '      <noscript><div class="callout warn">The county explorer needs JavaScript. You can still browse every <a href="states/">state hub</a> below, or download the <a href="data/counties-full.json">full county dataset (JSON)</a>.</div></noscript>\n'
        '      <div class="table-wrap">\n'
        '        <table class="data" id="ex-table" aria-label="US counties: HUD Fair Market Rents and FEMA National Risk Index">\n'
        '          <thead id="ex-thead"></thead>\n'
        '          <tbody id="ex-tbody"><tr><td colspan="13" class="loading" style="padding:24px">Loading county database…</td></tr></tbody>\n'
        '        </table>\n'
        '      </div>\n'
        '      <div class="pager" id="ex-pager"></div>\n'
        '      <div class="compare-panel" id="ex-compare"><h3>Compare counties</h3><p class="compare-empty">Tick up to four counties in the table to compare their rents, risk scores and expected annual loss side by side.</p></div>\n'
        '      <p class="small muted" style="margin:14px 0 0">FMR = HUD Fair Market Rent for the county\'s headline HUD FMR area (40th-percentile gross rent benchmark, not asking rent). Risk score = FEMA National Risk Index overall score (0–100). EAL = expected annual loss. “2BR vs FY26” compares with HUD\'s FY2026 revised schedule. <a href="methodology.html">Read the methodology</a>.</p>\n'
        '    </div>\n'
        '  </div>\n'
        '</section>\n'
    ).format(n=META["counties"], sort_opts=sort_opts)
    body.append(explorer)

    # ----- how to read
    body.append(
        '<section class="section" aria-labelledby="read-h">\n'
        '  <div class="container">\n'
        '    <h2 id="read-h">How to read the numbers</h2>\n'
        '    <p class="sub">Two federal datasets, two different questions. They are shown side by side without mixing them into a single score.</p>\n'
        '    <div class="grid grid-3">\n'
        '      <div class="card card-pad"><h3>Fair Market Rent (FMR)</h3><p>HUD\'s estimate of the <strong>40th-percentile gross rent</strong> (rent plus tenant-paid utilities) for standard-quality units in a HUD FMR area. It sets Housing Choice Voucher payment standards and several program rent ceilings — it is <strong>not</strong> an asking rent, a median or a market average.</p></div>\n'
        '      <div class="card card-pad"><h3>National Risk Index (NRI)</h3><p>FEMA\'s baseline index for <strong>18 natural hazards</strong>, combining expected annual loss, social vulnerability and community resilience into a 0–100 score and five ratings from Very Low to Very High. It is a relative index, not a forecast or an insurance rate.</p></div>\n'
        '      <div class="card card-pad"><h3>Comparing counties</h3><p>Outside New England, counties belong to one HUD FMR area. In six New England states HUD publishes town-level rows, so a county that spans several HUD areas uses the area covering the largest share of its population for the headline figures (all sub-areas are listed on the county page). No values are averaged or estimated.</p></div>\n'
        '    </div>\n'
        '  </div>\n'
        '</section>\n'
    )

    # ----- extremes
    body.append(
        '<section class="section" aria-labelledby="extremes-h">\n'
        '  <div class="container">\n'
        '    <h2 id="extremes-h">Extremes at a glance</h2>\n'
        '    <p class="sub">Top ten counties in the database for each measure. Links open the county profile where one exists, otherwise the state hub row for that county.</p>\n'
        '    <div class="grid grid-2">\n'
        '      <div class="card card-pad"><h3>Highest 2-bedroom Fair Market Rent ({yr})</h3>{a}</div>\n'
        '      <div class="card card-pad"><h3>Lowest 2-bedroom Fair Market Rent ({yr})</h3>{b}</div>\n'
        '      <div class="card card-pad"><h3>Highest FEMA National Risk Index score</h3>{c}</div>\n'
        '      <div class="card card-pad"><h3>Largest 2-bedroom FMR increase, {prev} → {yr}</h3>{d}</div>\n'
        '    </div>\n'
        '  </div>\n'
        '</section>\n'.format(
            yr=FMR_YEAR, prev=PREV_FMR_YEAR,
            a=rank_list_html(top_rent, lambda c: money(c["fmr"][2]), lambda c: c["state"]),
            b=rank_list_html(low_rent, lambda c: money(c["fmr"][2]), lambda c: c["state"]),
            c=rank_list_html(top_risk, lambda c: num1(c["nri"]["risk_score"]), lambda c: c["state"] + " · " + c["nri"]["risk_rating"]),
            d=rank_list_html(top_yoy, lambda c: delta_html(c["yoy"][2]), lambda c: c["state"]),
        )
    )

    # ----- states grid
    cards = "".join(state_card_html(s) for s in STATES_BY_NAME)
    body.append(
        '<section class="section" aria-labelledby="states-h">\n'
        '  <div class="container">\n'
        '    <h2 id="states-h">Browse by state</h2>\n'
        '    <p class="sub">Each state hub has state median and average rents by bedroom, the highest and lowest rent counties, the highest-risk counties, leading hazards and a renter checklist. <a href="states/">Open the state overview table →</a></p>\n'
        '    <div class="state-grid">{cards}</div>\n'
        '  </div>\n'
        '</section>\n'.format(cards=cards)
    )

    # ----- sources block
    body.append(
        '<section class="section" aria-labelledby="trust-h">\n'
        '  <div class="container">\n'
        '    <div class="card card-pad">\n'
        '      <h2 id="trust-h" style="font-size:1.25rem">Built from official files — no estimates</h2>\n'
        '      <p class="sub">Every rent and hazard figure on this site is read directly from the two federal files below, matched by 5-digit county FIPS code (3,144 of 3,144 matched, zero missing core values). State and national medians and year-over-year changes are arithmetic aggregates of those county values and are labelled as such.</p>\n'
        '      <div class="grid grid-2">\n'
        '        <div><h3>HUD Fair Market Rents — {yr}</h3><p class="muted small">U.S. Department of Housing and Urban Development · effective {eff} · 91 FR 56156. County and New England town rows: 4,764 → 3,144 county-equivalents. <a href="{fmr_url}" rel="noopener">FY27_FMRs.xlsx</a> · <a href="{fmr_page}" rel="noopener">dataset page</a></p></div>\n'
        '        <div><h3>FEMA National Risk Index — {nri}</h3><p class="muted small">Federal Emergency Management Agency · 18 hazards · 3,232 county rows in the file; 3,144 in the 50 states + DC. <a href="{nri_url}" rel="noopener">NRI_Table_Counties.csv</a> · <a href="{nri_page}" rel="noopener">dataset page</a></p></div>\n'
        '      </div>\n'
        '      <p class="small muted" style="margin:12px 0 0">Retrieved {date}. RentRiskAtlas is independent and not affiliated with HUD or FEMA. This product uses FEMA\'s National Risk Index dataset but is not endorsed by FEMA. <a href="methodology.html">Methodology &amp; limitations</a> · <a href="about.html">About</a></p>\n'
        '    </div>\n'
        '  </div>\n'
        '</section>\n'.format(yr=FMR_YEAR, eff=META["fmr_effective"], fmr_url=META["fmr_url"], fmr_page=META["fmr_page"],
                             nri=NRI_VERSION, nri_url=META["nri_url"], nri_page=META["nri_page"], date=BUILD_DATE_HUMAN)
    )
    body.append('<div class="container">' + ad_slot("home-bottom") + '</div>\n')

    ld = [
        {
            "@context": "https://schema.org", "@type": "WebSite",
            "name": "RentRiskAtlas",
            "alternateName": "US County Rent & Natural Hazard Risk Database",
            "url": SITE_URL,
            "description": "Searchable database of HUD Fair Market Rents (FY2027) and FEMA National Risk Index (December 2025) values for 3,144 US counties.",
            "inLanguage": "en-US",
        },
        {
            "@context": "https://schema.org", "@type": "Dataset",
            "name": "US County Rent & Natural Hazard Risk Database (HUD FY2027 FMR + FEMA NRI v1.20)",
            "description": "County-level Fair Market Rents for 0–4 bedrooms (HUD FY2027, effective October 1, 2026), FY2026 revised comparison, and FEMA National Risk Index (v1.20, December 2025) risk scores, ratings, expected annual loss, social vulnerability, community resilience and 18 hazard scores for 3,144 counties in the 50 US states and DC.",
            "url": SITE_URL,
            "version": BUILD_DATE,
            "datePublished": BUILD_DATE,
            "dateModified": BUILD_DATE,
            "isAccessibleForFree": True,
            "license": "https://www.usa.gov/government-copyright",
            "creator": {"@type": "Organization", "name": "RentRiskAtlas"},
            "publisher": {"@type": "Organization", "name": "RentRiskAtlas"},
            "spatialCoverage": {"@type": "Place", "name": "United States"},
            "temporalCoverage": "FY2027 (2026-10-01/2027-09-30); FEMA NRI v1.20 (December 2025)",
            "keywords": ["Fair Market Rent", "HUD FMR", "FEMA National Risk Index", "US counties", "natural hazard risk", "expected annual loss", "rent"],
            "variableMeasured": [
                {"@type": "PropertyValue", "name": "Fair Market Rent, 0-bedroom (USD/month)"},
                {"@type": "PropertyValue", "name": "Fair Market Rent, 1-bedroom (USD/month)"},
                {"@type": "PropertyValue", "name": "Fair Market Rent, 2-bedroom (USD/month)"},
                {"@type": "PropertyValue", "name": "Fair Market Rent, 3-bedroom (USD/month)"},
                {"@type": "PropertyValue", "name": "Fair Market Rent, 4-bedroom (USD/month)"},
                {"@type": "PropertyValue", "name": "FEMA National Risk Index overall risk score (0-100)"},
                {"@type": "PropertyValue", "name": "Expected annual loss (USD/year)"},
                {"@type": "PropertyValue", "name": "Social vulnerability score"},
                {"@type": "PropertyValue", "name": "Community resilience score"},
            ],
            "distribution": [{
                "@type": "DataDownload", "encodingFormat": "application/json",
                "contentUrl": SITE_URL + "data/counties-full.json",
                "name": "Full county dataset (JSON)",
            }],
            "citation": [
                "U.S. Department of Housing and Urban Development, FY 2027 Fair Market Rents, County Level Data (FY27_FMRs.xlsx), effective October 1, 2026, https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27_FMRs.xlsx",
                "Federal Emergency Management Agency, National Risk Index, v1.20 (December 2025), NRI_Table_Counties.csv, https://www.fema.gov/about/reports-and-data/openfema/nri/v120/NRI_Table_Counties.zip",
            ],
        },
    ]
    page = layout(title, desc, "", 0, "\n".join(body), active="home", jsonld_blocks=ld,
                  body_scripts='<script src="assets/app.js" defer></script>\n')
    write("index.html", page)


# --------------------------------------------------------------------------- states index

def build_states_index():
    title = "US States: Rent & Natural Hazard Risk Overview | RentRiskAtlas"
    desc = "Compare all 50 states and DC: county median HUD FY2027 Fair Market Rents, year-over-year change, FEMA National Risk Index scores and leading natural hazards."
    if not (140 <= len(desc) <= 160):
        desc = "Compare all 50 states and DC: county median HUD FY2027 Fair Market Rents (0–4BR), year-over-year change, FEMA National Risk Index scores and leading natural hazards."
    assert 55 <= len(title) <= 65, (len(title), title)
    assert 140 <= len(desc) <= 160, (len(desc), desc)

    rows = []
    for s in STATES_BY_NAME:
        top_h = s["hazards"][0] if s["hazards"] else None
        rows.append(
            '<tr><td><a class="rowlink" href="{slug}.html">{name}</a></td>'
            '<td class="num">{n}</td><td class="num">{pop}</td><td class="num"><strong>{med}</strong></td>'
            '<td class="num">{yoy}</td><td class="num">{risk}</td><td class="num">{hi}</td><td>{th}</td></tr>'.format(
                slug=s["slug"], name=esc(s["name"]), n=s["n_counties"], pop="{:,}".format(s["population"]),
                med=money(s["fmr_median"][2]), yoy=delta_html(s["yoy_median"][2]), risk=num1(s["risk_mean"]),
                hi=s["high_risk_n"],
                th=("{} <span class=\"muted\">({})</span>".format(esc(top_h["name"]), num1(top_h["mean_score"])) if top_h else "—"),
            )
        )
    body = (
        breadcrumb_html([("Home", "../"), ("States", None)], "../")
        + '<div class="page-head"><div class="container"><h1>US States: Rent &amp; Natural Hazard Risk Overview</h1>'
        '<p class="lead">All 50 states and DC in one table. Rent figures are county-level HUD Fair Market Rents ({yr}); risk figures are FEMA National Risk Index (December 2025) scores averaged across each state\'s counties. Open a state for its county rankings, leading hazards and renter checklist.</p></div></div>\n'.format(yr=FMR_YEAR)
        + '<div class="container">\n'
        + '<div class="section"><div class="table-wrap"><table class="data">'
        '<caption>Sorted alphabetically. “Median 2BR” is the median county 2-bedroom FMR in the state; “FY26→27” is the change in that median; “Risk avg” is the mean county NRI overall risk score (0–100); “Rel. High+” counts counties rated Relatively High or Very High; “Top hazard” is the hazard with the highest mean county risk score in the state.</caption>'
        '<thead><tr><th scope="col">State</th><th scope="col" class="num">Counties</th><th scope="col" class="num">Population (2024)</th>'
        '<th scope="col" class="num">Median 2BR FMR</th><th scope="col" class="num">FY26→27</th><th scope="col" class="num">Risk avg</th>'
        '<th scope="col" class="num">Rel. High+</th><th scope="col">Top hazard (mean score)</th></tr></thead>'
        '<tbody>' + "".join(rows) + '</tbody></table></div>'
        '<p class="small muted" style="margin-top:10px">State medians and averages are arithmetic aggregates of the county headline FMRs and NRI scores — see <a href="../methodology.html">Methodology</a>. <a href="../">Search all counties →</a></p>'
        '</div>\n</div>\n'
    )
    ld = [breadcrumb_jsonld([("Home", ""), ("States", "states/")], "states/")]
    write("states/index.html", layout(title, desc, "states/", 1, body, active="states", jsonld_blocks=ld))


# --------------------------------------------------------------------------- state page

def state_hazard_table_html(s, rel):
    rows = []
    for h in s["hazards"][:6]:
        tip = HAZARD_TIPS.get(h["code"])
        rows.append(
            '<tr><td><strong>{name}</strong></td><td class="num">{mean}</td><td class="num">{hi} of {app}</td>'
            '<td><a href="{rel}{page}">{county}</a></td><td class="num">{score}</td><td>{badge}</td><td class="num">{eal}</td></tr>'.format(
                name=esc(h["name"]), mean=num1(h["mean_score"]), hi=h["high_count"], app=h["applicable"],
                rel=rel, page=esc(h["top_page"]), county=esc(h["top_county"]), score=num1(h["top_score"]),
                badge=badge(h["top_rating"]), eal=eal_compact(h["top_eal"]) if h["top_eal"] else "—",
            )
        )
    return (
        '<div class="table-wrap"><table class="data">'
        '<caption>The six hazards with the highest mean county risk score in {state}. “Rated” counts counties where FEMA rates the hazard (excludes Not Applicable / Insufficient Data); “Rel. High+” counts counties rated Relatively High or Very High.</caption>'
        '<thead><tr><th scope="col">Hazard</th><th scope="col" class="num">Mean risk score</th><th scope="col" class="num">Rel. High+ / rated</th>'
        '<th scope="col">Highest county</th><th scope="col" class="num">County score</th><th scope="col">Rating</th><th scope="col" class="num">County EAL / yr</th></tr></thead>'
        '<tbody>{rows}</tbody></table></div>'
    ).format(state=esc(s["name"]), rows="".join(rows))


def state_checklist_html(s, rel):
    items = []
    items.append("<li><strong>Read the lease first and compare with the FMR</strong> HUD's Fair Market Rent is a 40th-percentile gross-rent benchmark used for voucher payment standards — not an asking rent. Check what the rent includes (tenant-paid utilities, parking, fees) before comparing a unit with the {yr} FMR.</li>".format(yr=FMR_YEAR))
    items.append("<li><strong>Renters insurance basics</strong> Standard renters policies cover personal property and liability; review exclusions, deductibles and any coverage limits the landlord requires before signing.</li>")
    hz = list(s["hazards"])
    chosen = [h for h in hz if h["high_count"] > 0][:5]
    if len(chosen) < 3:
        for h in hz:
            if h not in chosen:
                chosen.append(h)
            if len(chosen) >= 3:
                break
    for h in chosen:
        tip = HAZARD_TIPS.get(h["code"])
        if not tip:
            continue
        name, text, url, linktext = tip
        stat = ("{} of {} counties with a rating are rated Relatively High or higher for {} (mean score {}).".format(
            h["high_count"], h["applicable"], name.lower(), num1(h["mean_score"]))
            if h["high_count"] > 0 else
            "No {} county is rated Relatively High or higher for {}, but the state mean score is {}.".format(
                s["name"], name.lower(), num1(h["mean_score"])))
        link = ' <a href="{}" rel="noopener">{}</a>'.format(url, esc(linktext)) if url else ""
        items.append("<li><strong>{} — {}</strong> {} {}{}</li>".format(esc(name), esc(stat.rstrip(".")), esc(text), "", link))
    items.append("<li><strong>State lease &amp; notice forms</strong> LeaseOrbit publishes state-aware residential lease drafts and landlord notice templates for {state} (external tool, same publisher; not a law firm).</li>".format(state=esc(s["name"])))
    return '<ul class="checklist">{}</ul><p class="small muted" style="margin-top:10px">General information only — not legal, insurance, or financial advice. Hazard counts are from FEMA\'s National Risk Index (December 2025).</p>'.format("".join(items))


def build_state_page(s):
    st = s["abbr"]
    cs = sorted(BY_STATE[st], key=lambda c: c["name"].lower())
    rel = "../"
    title = state_title(s)
    desc = state_desc(s)
    slug = s["slug"]

    # ---- intro narrative
    med2 = s["fmr_median"][2]
    nat2 = NAT["fmr_median"][2]
    d_nat = (med2 - nat2) / nat2 * 100.0
    lead = (
        "{state} has {n} county-level jurisdictions. HUD's {yr} 2-bedroom Fair Market Rent across them has a county median of {med} a month "
        "— {dn} the national county median of {natmed}; the highest is {hi} in {hicounty}, the lowest {lo} in {locounty}. "
        "FEMA's National Risk Index gives {state} counties a mean overall risk score of {risk} (0–100), with {hrn} of {n} counties rated Relatively High or Very High. "
        "The table below compares rent and hazard risk county by county."
    ).format(
        state=esc(s["name"]), n=s["n_counties"], yr=FMR_YEAR, med=money(med2), dn=rel_phrase(d_nat), natmed=money(nat2),
        hi=money(s["rent_max"]["value"]), hicounty=esc(s["rent_max"]["county"]), lo=money(s["rent_min"]["value"]),
        locounty=esc(s["rent_min"]["county"]), risk=num1(s["risk_mean"]), hrn=s["high_risk_n"],
    )
    if s["n_counties"] == 1:
        lead = (
            "{state} is a single county-equivalent. HUD's {yr} 2-bedroom Fair Market Rent is {med} a month — {dn} the national county median of {natmed}. "
            "FEMA's National Risk Index gives it an overall risk score of {risk} (0–100), rated {rating}. "
            "County and state figures below are therefore the same."
        ).format(state=esc(s["name"]), yr=FMR_YEAR, med=money(med2), dn=rel_phrase(d_nat), natmed=money(nat2),
                 risk=num1(s["risk_max"]["value"]), rating=max(cs, key=lambda c: c["nri"]["risk_score"])["nri"]["risk_rating"])

    bc = [("Home", "../"), ("States", "./"), (s["name"], None)]

    out = []
    out.append(breadcrumb_html(bc, rel))
    out.append(
        '<div class="page-head"><div class="container"><h1>{name} Rent &amp; Natural Hazard Risk by County</h1>'
        '<p class="lead">{lead}</p></div></div>\n'.format(name=esc(s["name"]), lead=lead)
    )
    out.append('<div class="container">\n')
    out.append(
        '<div class="stat-row" style="margin-top:18px">'
        '<div class="stat"><div class="k">County equivalents</div><div class="v">{n}</div><div class="n">{term}</div></div>'
        '<div class="stat"><div class="k">Population (HUD, 2024)</div><div class="v">{pop}</div><div class="n">sum of county population</div></div>'
        '<div class="stat"><div class="k">Median 2BR FMR ({yr})</div><div class="v">{med}</div><div class="n">{yoy} vs FY2026 median</div></div>'
        '<div class="stat"><div class="k">Mean county risk score</div><div class="v">{risk}</div><div class="n">FEMA NRI, 0–100 scale</div></div>'
        '<div class="stat"><div class="k">Relatively High or Very High risk</div><div class="v">{hrn}</div><div class="n">of {n} counties</div></div>'
        '</div>\n'.format(n=s["n_counties"], term=esc(s["term_note"]), pop="{:,}".format(s["population"]), yr=FMR_YEAR,
                         med=money(med2), yoy=delta_html(s["yoy_median"][2]), risk=num1(s["risk_mean"]), hrn=s["high_risk_n"])
    )
    out.append(ad_slot("state-top"))

    # ---- FMR section
    beds = ["0BR", "1BR", "2BR", "3BR", "4BR"]
    def row(label, vals, fmt="money"):
        cells = []
        for v in vals:
            if fmt == "money":
                cells.append('<td class="num">{}</td>'.format(money(v)))
            elif fmt == "pct":
                cells.append('<td class="num">{}</td>'.format(signed_pct(v)))
            else:
                cells.append('<td class="num">{}</td>'.format(v))
        return "<tr><th scope=\"row\">{}</th>{}</tr>".format(label, "".join(cells))

    vs_nat = [(s["fmr_median"][i] - NAT["fmr_median"][i]) / NAT["fmr_median"][i] * 100.0 for i in range(5)]
    fmr_rows = (
        row("State median ({} {})".format(s["n_counties"], "county" if s["n_counties"] == 1 else "counties"), s["fmr_median"])
        + row("State average across counties", s["fmr_mean"])
        + row("FY2026 state median (revised)", s["fmr26_median"])
        + row("Change in state median, FY26→27", s["yoy_median"], "pct")
        + row("US county median (3,144 counties)", NAT["fmr_median"])
        + row("State median vs US median", vs_nat, "pct")
    )
    out.append(
        '<section class="section" aria-labelledby="rent-h">\n'
        '<h2 id="rent-h">Fair Market Rents in {name} ({yr})</h2>\n'
        '<p class="sub">{fmr_sub}</p>\n'
        '<div class="table-wrap"><table class="data"><thead><tr><th scope="col">Measure</th><th scope="col" class="num">Studio (0BR)</th><th scope="col" class="num">1BR</th><th scope="col" class="num">2BR</th><th scope="col" class="num">3BR</th><th scope="col" class="num">4BR</th></tr></thead>'
        '<tbody>{rows}</tbody></table></div>\n'
        '<p class="small muted" style="margin-top:8px">{range_txt}<a href="{rel}methodology.html">Methodology</a>.</p>\n'
        '</section>\n'.format(name=esc(s["name"]), yr=FMR_YEAR, n=s["n_counties"], rows=fmr_rows,
                              fmr_sub=("Monthly gross rents by bedroom count for the single county-equivalent; HUD does not publish an official state rent."
                                       if s["n_counties"] == 1 else
                                       "Monthly gross rents by bedroom count. Medians and averages are simple (unweighted) statistics across the state\'s {} county-level headline FMRs; HUD sets FMRs for FMR areas, not for counties, and does not publish an official state rent.".format(s["n_counties"])),
                              range_txt=("Only one county-equivalent is reported, so there is no county range. "
                                         if s["rent_max"]["value"] == s["rent_min"]["value"] else
                                         "The 2-bedroom county FMRs range from {lo} ({locounty}) to {hi} ({hicounty}) — a spread of {spread}. ".format(
                                             lo=money(s["rent_min"]["value"]), locounty=esc(s["rent_min"]["county"]),
                                             hi=money(s["rent_max"]["value"]), hicounty=esc(s["rent_max"]["county"]),
                                             spread=money(s["rent_max"]["value"] - s["rent_min"]["value"]))),
                              rel=rel)
    )

    # ---- high/low rent counties
    def county_rent_rows(fips_list):
        trs = []
        for i, f in enumerate(fips_list, 1):
            c = BY_FIPS[f]
            trs.append(
                '<tr><td class="num">{i}</td><td><a href="{rel}{page}">{name}</a></td><td class="num"><strong>{rent}</strong></td>'
                '<td class="num">{yoy}</td><td class="num">{risk}</td><td>{badge}</td></tr>'.format(
                    i=i, rel=rel, page=esc(c["page"]), name=esc(c["name"]), rent=money(c["fmr"][2]),
                    yoy=delta_html(c["yoy"][2]), risk=num1(c["nri"]["risk_score"]), badge=badge(c["nri"]["risk_rating"])
                )
            )
        return "".join(trs)

    head_rent = '<thead><tr><th scope="col" class="num">#</th><th scope="col">County</th><th scope="col" class="num">2BR FMR</th><th scope="col" class="num">FY26→27</th><th scope="col" class="num">Risk score</th><th scope="col">Risk rating</th></tr></thead>'
    out.append(
        '<section class="section" aria-labelledby="rentrank-h">\n'
        '<h2 id="rentrank-h">Highest and lowest 2-bedroom rents in {name}</h2>\n'
        '<div class="grid grid-2">\n'
        '<div><h3>Highest 2BR Fair Market Rent</h3><div class="table-wrap"><table class="data">{head}<tbody>{hi}</tbody></table></div></div>\n'
        '<div><h3>Lowest 2BR Fair Market Rent</h3><div class="table-wrap"><table class="data">{head}<tbody>{lo}</tbody></table></div></div>\n'
        '</div>\n'
        '</section>\n'.format(name=esc(s["name"]), head=head_rent, hi=county_rent_rows(s["top_rent"]), lo=county_rent_rows(s["low_rent"]))
    )

    # ---- YoY changes
    def yoy_rows(fips_list):
        trs = []
        for f in fips_list:
            c = BY_FIPS[f]
            trs.append(
                '<tr><td><a href="{rel}{page}">{name}</a></td><td class="num">{p26}</td><td class="num">{p27}</td><td class="num">{d}</td></tr>'.format(
                    rel=rel, page=esc(c["page"]), name=esc(c["name"]), p26=money(c["fmr26"][2]), p27=money(c["fmr"][2]), d=delta_html(c["yoy"][2])
                )
            )
        return "".join(trs)
    head_yoy = '<thead><tr><th scope="col">County</th><th scope="col" class="num">FY2026 2BR</th><th scope="col" class="num">FY2027 2BR</th><th scope="col" class="num">Change</th></tr></thead>'
    out.append(
        '<section class="section" aria-labelledby="yoy-h">\n'
        '<h2 id="yoy-h">Largest year-over-year 2-bedroom FMR changes ({prev} → {yr})</h2>\n'
        '<p class="sub">Comparing HUD\'s FY2027 schedule with the FY2026 revised file for the same county and HUD area. Negative values mean the FY2027 FMR is lower.</p>\n'
        '<div class="grid grid-2">\n'
        '<div><h3>Biggest increases</h3><div class="table-wrap"><table class="data">{head}<tbody>{a}</tbody></table></div></div>\n'
        '<div><h3>Biggest decreases (or smallest increases)</h3><div class="table-wrap"><table class="data">{head}<tbody>{b}</tbody></table></div></div>\n'
        '</div>\n'
        '</section>\n'.format(prev=PREV_FMR_YEAR, yr=FMR_YEAR, head=head_yoy, a=yoy_rows(s["top_yoy"]), b=yoy_rows(s["low_yoy"]))
    )

    # ---- risk section
    rc = s["rating_counts"]
    max_rc = max(rc.values()) if rc else 1
    bars = []
    for rating in RATINGS_DESC:
        n = rc.get(rating, 0)
        pctw = (n / max_rc * 100.0) if max_rc else 0
        bars.append(
            '<div style="display:grid;grid-template-columns:150px 1fr 120px;gap:10px;align-items:center;margin:6px 0">'
            '<div>{badge}</div>'
            '<div style="background:var(--surface-2);border-radius:6px;height:14px"><div style="width:{w:.1f}%;background:var(--brand-2);height:14px;border-radius:6px"></div></div>'
            '<div class="num small">{n} counties ({p:.0f}%)</div></div>'.format(
                badge=badge(rating), w=pctw, n=n, p=(n / s["n_counties"] * 100.0) if s["n_counties"] else 0
            )
        )
    risk_top_rows = []
    for i, f in enumerate(s["top_risk"], 1):
        c = BY_FIPS[f]
        risk_top_rows.append(
            '<tr><td class="num">{i}</td><td><a href="{rel}{page}">{name}</a></td><td class="num"><strong>{score}</strong></td><td>{badge}</td>'
            '<td class="num">{eal}</td><td class="num">{rent}</td></tr>'.format(
                i=i, rel=rel, page=esc(c["page"]), name=esc(c["name"]), score=num1(c["nri"]["risk_score"]),
                badge=badge(c["nri"]["risk_rating"]), eal=eal_compact(c["nri"]["eal_total"]), rent=money(c["fmr"][2])
            )
        )
    top_h = s["hazards"][0] if s["hazards"] else None
    if s["n_counties"] == 1:
        dc = cs[0]
        risk_intro = (
            "FEMA's National Risk Index (v1.20, December 2025) rates {state} as {rating} overall (score {score} of 100, {pctl} national percentile), "
            "with an expected annual loss of {eal} a year. The state's hazard profile is the county's profile: {hz} has the highest risk score ({hzscore}), followed by {hz2} ({hz2score})."
        ).format(state=esc(s["name"]), rating=esc(dc["nri"]["risk_rating"]), score=num1(dc["nri"]["risk_score"]),
                 pctl=ordinal(round(dc["nri"]["risk_pctl"])), eal=eal_compact(dc["nri"]["eal_total"]),
                 hz=esc(top_h["name"]) if top_h else "—", hzscore=num1(top_h["mean_score"]) if top_h else "—",
                 hz2=esc(s["hazards"][1]["name"]) if len(s["hazards"]) > 1 else "—",
                 hz2score=num1(s["hazards"][1]["mean_score"]) if len(s["hazards"]) > 1 else "—")
    else:
        risk_intro = (
            "FEMA's National Risk Index (v1.20, December 2025) gives {state} counties a mean overall risk score of {mean} and a median of {median} on a 0–100 scale. "
            "{hrn} of {n} counties are rated Relatively High or Very High overall; {vh} are rated Very High. "
            "{top} Across the state, the hazard with the highest mean county risk score is {hz} ({hzscore}), followed by {hz2} ({hz2score})."
        ).format(state=esc(s["name"]), mean=num1(s["risk_mean"]), median=num1(s["risk_median"]), hrn=s["high_risk_n"],
                 n=s["n_counties"], vh=rc.get("Very High", 0),
                 top=("Note that FEMA's Risk Index is dominated by expected annual loss, so its scores track population and building value as well as hazard exposure." if s["n_counties"] > 3 else ""),
                 hz=esc(top_h["name"]) if top_h else "—", hzscore=num1(top_h["mean_score"]) if top_h else "—",
                 hz2=esc(s["hazards"][1]["name"]) if len(s["hazards"]) > 1 else "—",
                 hz2score=num1(s["hazards"][1]["mean_score"]) if len(s["hazards"]) > 1 else "—")
    out.append(
        '<section class="section" aria-labelledby="risk-h">\n'
        '<h2 id="risk-h">Natural hazard risk in {name} (FEMA National Risk Index)</h2>\n'
        '<p class="sub">{risk_intro}</p>\n'
        '<div class="grid grid-2">\n'
        '<div class="card card-pad"><h3>Counties by overall risk rating</h3>{bars}<p class="small muted" style="margin:10px 0 0">Rating categories from FEMA\'s National Risk Index; bars scaled to the largest category.</p></div>\n'
        '<div class="card card-pad"><h3>What the NRI combines</h3><p class="small">The overall Risk Index combines <strong>expected annual loss</strong> (EAL, in dollars per year), <strong>social vulnerability</strong> (SoVI) and <strong>community resilience</strong> (RESL). A county rated Very High has one of the highest composite scores in the country; the score is a relative percentile-style index, not a probability.</p><p class="small" style="margin:0">State total expected annual loss across all {n} counties: <strong>{eal}</strong> per year. <a href="{rel}methodology.html#nri">How to read NRI scores →</a></p></div>\n'
        '</div>\n'
        '<h3 style="margin-top:20px">Highest-risk counties in {name}</h3>\n'
        '<div class="table-wrap"><table class="data"><thead><tr><th scope="col" class="num">#</th><th scope="col">County</th><th scope="col" class="num">Overall risk score</th><th scope="col">Rating</th><th scope="col" class="num">EAL / yr</th><th scope="col" class="num">2BR FMR</th></tr></thead><tbody>{rows}</tbody></table></div>\n'
        '<p class="small muted" style="margin-top:8px">Top ten of {n} counties by FEMA NRI overall risk score. <a href="#allcounties">See all counties →</a></p>\n'
        '</section>\n'.format(
            name=esc(s["name"]), risk_intro=risk_intro, bars="".join(bars), eal=eal_compact(s["eal_total"]),
            rel=rel, rows="".join(risk_top_rows), n=s["n_counties"])
    )

    # ---- leading hazards
    out.append(
        '<section class="section" aria-labelledby="haz-h">\n'
        '<h2 id="haz-h">Leading hazards in {name}</h2>\n'
        '<p class="sub">The six FEMA NRI hazards with the highest mean county risk score in {name}. Each row shows the county with the highest score for that hazard and how many counties are rated Relatively High or Very High.</p>\n'
        '{table}\n'
        '<p class="small muted" style="margin-top:8px">Hazards that FEMA marks Not Applicable or Insufficient Data for every county in a state are omitted from this table. Full 18-hazard data for every county is in the <a href="{rel}data/counties-full.json">county dataset</a>.</p>\n'
        '</section>\n'.format(name=esc(s["name"]), table=state_hazard_table_html(s, rel), rel=rel)
    )

    # ---- checklist
    out.append(
        '<section class="section" aria-labelledby="check-h">\n'
        '<h2 id="check-h">{name} renter &amp; insurance checklist</h2>\n'
        '<p class="sub">Data-driven prompts for {name} renters: each hazard item cites how many counties in the state carry that FEMA risk rating. This is general information, not advice.</p>\n'
        '{list}\n'
        '</section>\n'.format(name=esc(s["name"]), list=state_checklist_html(s, rel))
    )

    # ---- all counties table
    all_rows = []
    for c in cs:
        featured = c["featured"]
        name_html = ('<a class="rowlink" href="{rel}{page}">{n}</a>'.format(rel=rel, page=esc(c["page"]), n=esc(c["name"]))
                     if featured else esc(c["name"]))
        if c["reeval"]:
            name_html += ' <span class="badge na" title="HUD lists FY2026 FMRs as still in effect for this area pending reevaluation">FY26 in effect</span>'
        all_rows.append(
            '<tr id="c{fips}"><td>{name}</td>'
            '<td class="num">{r0}</td><td class="num">{r1}</td><td class="num"><strong>{r2}</strong></td><td class="num">{r3}</td><td class="num">{r4}</td>'
            '<td class="num">{yoy}</td><td class="num">{risk}</td><td>{badge}</td><td class="num">{eal}</td><td class="num">{pop}</td></tr>'.format(
                fips=c["fips"], name=name_html, r0=money(c["fmr"][0]), r1=money(c["fmr"][1]), r2=money(c["fmr"][2]),
                r3=money(c["fmr"][3]), r4=money(c["fmr"][4]), yoy=delta_html(c["yoy"][2]),
                risk=num1(c["nri"]["risk_score"]), badge=badge(c["nri"]["risk_rating"]),
                eal=eal_compact(c["nri"]["eal_total"]), pop="{:,}".format(c["pop2024"])
            )
        )
    notes = []
    if s["abbr"] == "CT":
        notes.append("Connecticut's county-equivalents are its nine planning regions, the units HUD and FEMA both use since 2022.")
    if s["abbr"] == "LA":
        notes.append("Louisiana's county-equivalents are parishes.")
    if s["abbr"] == "AK":
        notes.append("Alaska's county-equivalents include boroughs, census areas, municipalities and one city-and-borough.")
    if s["abbr"] == "VA":
        notes.append("Virginia's independent cities are county-equivalents and are listed alongside counties.")
    if s["n_reeval"]:
        notes.append("{} county/counties in {} sit in HUD FMR areas where HUD lists FY2026 FMRs as still in effect as of October 1, 2026 pending a reevaluation request (see each county profile).".format(s["n_reeval"], esc(s["name"])))
    out.append(
        '<section class="section" id="allcounties" aria-labelledby="all-h">\n'
        '<h2 id="all-h">All {name} counties ({n})</h2>\n'
        '<p class="sub">Headline county FMR = the HUD FMR area covering the largest share of county population where a county spans several areas (15 New England counties nationwide). Rows highlighted by search links show the county\'s exact figures here.</p>\n'
        '<div class="table-wrap"><table class="data">'
        '<thead><tr><th scope="col">County</th><th scope="col" class="num">0BR</th><th scope="col" class="num">1BR</th><th scope="col" class="num">2BR</th><th scope="col" class="num">3BR</th><th scope="col" class="num">4BR</th>'
        '<th scope="col" class="num">2BR vs FY26</th><th scope="col" class="num">Risk score</th><th scope="col">Risk rating</th><th scope="col" class="num">EAL / yr</th><th scope="col" class="num">Population</th></tr></thead>'
        '<tbody>{rows}</tbody></table></div>\n'
        '{notes}\n'
        '{src}\n'
        '</section>\n'.format(name=esc(s["name"]), n=s["n_counties"], rows="".join(all_rows),
                              notes=('<ul class="note-list" style="margin-top:10px">' + "".join("<li>" + x + "</li>" for x in notes) + "</ul>") if notes else "",
                              src=source_note_html(rel))
    )

    out.append(related_tools_html(rel))
    out.append('</div>\n')

    ld = [breadcrumb_jsonld([("Home", ""), ("States", "states/"), (s["name"], "states/{}.html".format(slug))], "states/{}.html".format(slug))]
    page = layout(title, desc, "states/{}.html".format(slug), 1, "\n".join(out), active="states", jsonld_blocks=ld)
    write("states/{}.html".format(slug), page)


# --------------------------------------------------------------------------- counties index

def build_counties_index():
    title = "All 150 Featured US County Rent & Hazard Profiles | RentRiskAtlas"
    desc = "Browse 150 featured US county profiles: FY2027 HUD Fair Market Rents (0–4BR), year-over-year change, FEMA National Risk Index scores and expected annual loss."
    if not (140 <= len(desc) <= 160):
        desc = "Browse 150 featured US county rent and hazard profiles: FY2027 HUD Fair Market Rents, FEMA National Risk Index scores, expected annual loss and hazard details."
    assert 55 <= len(title) <= 65, (len(title), title)
    assert 140 <= len(desc) <= 160, (len(desc), desc)
    feats = sorted([c for c in COUNTIES if c["featured"]], key=lambda c: (c["state_name"], c["name"].lower()))
    rows = []
    for c in feats:
        rows.append(
            '<tr><td><a class="rowlink" href="{slug}.html">{name}</a></td><td>{st}</td><td class="num"><strong>{r2}</strong></td>'
            '<td class="num">{yoy}</td><td class="num">{risk}</td><td>{badge}</td><td class="num">{eal}</td><td class="num">{pop}</td></tr>'.format(
                slug=c["slug"], name=esc(c["name"]), st=esc(c["state_name"]), r2=money(c["fmr"][2]), yoy=delta_html(c["yoy"][2]),
                risk=num1(c["nri"]["risk_score"]), badge=badge(c["nri"]["risk_rating"]), eal=eal_compact(c["nri"]["eal_total"]),
                pop="{:,}".format(c["pop2024"])
            )
        )
    body = (
        breadcrumb_html([("Home", "../"), ("County profiles", None)], "../")
        + '<div class="page-head"><div class="container"><h1>Featured US County Rent &amp; Hazard Profiles</h1>'
        '<p class="lead">{n} county profiles, each with a full HUD Fair Market Rent table, state and national comparisons, a FEMA National Risk Index breakdown for 18 hazards and a renter checklist. Selection rule: for every state and DC, the most populous county, the county with the highest expected annual loss per resident, and the highest 2-bedroom FMR county, then the largest remaining counties by population to {n}.</p></div></div>\n'.format(n=len(feats))
        + '<div class="container"><div class="section"><div class="table-wrap"><table class="data">'
        '<caption>Sorted by state, then county name. Every one of the 3,144 counties also has a row on its state hub — use the <a href="../">county database search</a> to find any county.</caption>'
        '<thead><tr><th scope="col">County</th><th scope="col">State</th><th scope="col" class="num">2BR FMR (FY2027)</th><th scope="col" class="num">FY26→27</th><th scope="col" class="num">Risk score</th><th scope="col">Risk rating</th><th scope="col" class="num">EAL / yr</th><th scope="col" class="num">Population</th></tr></thead>'
        '<tbody>' + "".join(rows) + '</tbody></table></div>'
        '<p class="small muted" style="margin-top:10px"><a href="../">Search the full county database →</a> · <a href="../states/">State overview →</a></p>'
        '</div></div>\n'
    )
    ld = [breadcrumb_jsonld([("Home", ""), ("County profiles", "counties/")], "counties/")]
    write("counties/index.html", layout(title, desc, "counties/", 1, body, active="counties", jsonld_blocks=ld))


# --------------------------------------------------------------------------- county page

def top_hazards(c, n=4):
    items = [(code, h) for code, h in c["hazards"].items() if "score" in h]
    items.sort(key=lambda x: (-x[1]["score"], HAZ_NAME[x[0]]))
    return items[:n]


def county_lead(c, s):
    f = c["fmr"]
    nri = c["nri"]
    nat2 = NAT["fmr_median"][2]
    d_nat = (f[2] - nat2) / nat2 * 100.0
    if s["n_counties"] > 1:
        d_st = (f[2] - s["fmr_median"][2]) / s["fmr_median"][2] * 100.0
        first = ("{n}, {sn}, has a {yr} HUD Fair Market Rent of {r2} a month for a 2-bedroom home — {dst} the {sn} county median of {stmed} "
                 "and {dnat} the national county median of {natmed}.").format(
            n=esc(c["name"]), sn=esc(c["state_name"]), yr=FMR_YEAR, r2=money(f[2]), dst=rel_phrase(d_st),
            stmed=money(s["fmr_median"][2]), dnat=rel_phrase(d_nat), natmed=money(nat2))
    else:
        first = ("{n} has a {yr} HUD Fair Market Rent of {r2} a month for a 2-bedroom home — {dnat} the national county median of {natmed}.").format(
            n=esc(c["name"]), yr=FMR_YEAR, r2=money(f[2]), dnat=rel_phrase(d_nat), natmed=money(nat2))
    y = c["yoy"][2]
    if y is None:
        yoy_txt = ""
    elif abs(y) < 0.05:
        yoy_txt = " That is unchanged from the FY2026 revised FMR of {}.".format(money(c["fmr26"][2]))
    else:
        yoy_txt = " That is {} {} from the FY2026 revised FMR of {}.".format("up" if y > 0 else "down", "{:.1f}%".format(abs(y)), money(c["fmr26"][2]))
    rank_txt = ""
    if s["n_counties"] > 1:
        rank_txt = " The 2-bedroom FMR ranks {} of {} counties in {}.".format(ordinal(c["rank_state_rent2"]), s["n_counties"], esc(s["name"]))
    th = top_hazards(c, 1)
    hz_txt = ""
    if th:
        code, h = th[0]
        hz_txt = " FEMA's National Risk Index rates the county's overall natural hazard risk as {} (score {} of 100, {} percentile nationally), with an expected annual loss of {} a year; {} scores highest among the 18 hazards ({} — {}, {} a year).".format(
            nri["risk_rating"], num1(nri["risk_score"]), ordinal(round(nri["risk_pctl"])), eal_compact(nri["eal_total"]),
            HAZ_NAME[code], num1(h["score"]), h["rating"], eal_compact(h["eal"] or 0))
    return first + yoy_txt + rank_txt + hz_txt


def county_checklist_html(c):
    items = []
    items.append("<li><strong>Check the asking rent against the FMR</strong> HUD's {yr} Fair Market Rent for a 2-bedroom unit here is {r2} a month (gross rent benchmark, 40th percentile — not an asking rent). Confirm what the rent includes before comparing.</li>".format(yr=FMR_YEAR, r2=money(c["fmr"][2])))
    items.append("<li><strong>Renters insurance basics</strong> Standard renters policies cover personal property and liability; review exclusions and deductibles before signing.</li>")
    for code, h in top_hazards(c, 4):
        tip = HAZARD_TIPS.get(code)
        if not tip:
            continue
        hname = HAZARD_TIPS[code][0] if code in HAZARD_TIPS else HAZ_NAME[code]
        text, url, linktext = tip[1], tip[2], tip[3]
        link = ' <a href="{}" rel="noopener">{}</a>'.format(url, esc(linktext)) if url else ""
        items.append(
            "<li><strong>{hname} — {rating} (score {score})</strong> FEMA's National Risk Index gives {county} a {hname} risk score of {score} ({rating}), with an expected annual loss of {eal} a year. {text}{link}</li>".format(
                hname=esc(hname), rating=esc(h["rating"]), score=num1(h["score"]), county=esc(c["name"]),
                eal=eal_compact(h["eal"] or 0), text=esc(text), link=link))
    items.append("<li><strong>Lease &amp; notice forms</strong> For {state}-specific residential lease drafts and landlord notice templates, see LeaseOrbit (external tool).</li>".format(state=esc(c["state_name"])))
    return '<ul class="checklist">{}</ul><p class="small muted" style="margin-top:10px">General information only — not legal, insurance, or financial advice. Hazard details are from FEMA\'s National Risk Index (December 2025).</p>'.format("".join(items))


def build_county_page(c):
    s = STATE_BY_ABBR[c["state"]]
    rel = "../"
    title = county_title(c)
    desc = county_desc(c)
    nri = c["nri"]
    st_med = s["fmr_median"]
    nat_med = NAT["fmr_median"]

    bc = [("Home", "../"), ("States", "../states/"), (s["name"], "../states/{}.html".format(s["slug"])), (c["name"], None)]

    out = []
    out.append(breadcrumb_html(bc, rel))
    out.append(
        '<div class="page-head"><div class="container"><h1>{name}, {sn}: Fair Market Rent &amp; Natural Hazard Risk</h1>'
        '<p class="lead">{lead}</p></div></div>\n'.format(name=esc(c["name"]), sn=esc(c["state_name"]), lead=county_lead(c, s))
    )
    out.append('<div class="container">\n')
    out.append(
        '<div class="stat-row" style="margin-top:18px">'
        '<div class="stat"><div class="k">2BR Fair Market Rent ({yr})</div><div class="v">{r2}</div><div class="n">{yoy} vs FY2026</div></div>'
        '<div class="stat"><div class="k">FEMA risk rating</div><div class="v" style="font-size:1.05rem;padding-top:4px">{badge}</div><div class="n">score {risk} of 100 · {pctl}th pct.</div></div>'
        '<div class="stat"><div class="k">Expected annual loss</div><div class="v">{eal}</div><div class="n">all 18 hazards combined, per year</div></div>'
        '<div class="stat"><div class="k">Population (HUD, 2024)</div><div class="v">{pop}</div><div class="n">NRI population {np}</div></div>'
        '<div class="stat"><div class="k">State rent rank (2BR)</div><div class="v">{rk}</div><div class="n">of {n} counties in {st}</div></div>'
        '</div>\n'.format(yr=FMR_YEAR, r2=money(c["fmr"][2]), yoy=delta_html(c["yoy"][2]), badge=badge(nri["risk_rating"]),
                         risk=num1(nri["risk_score"]), pctl=round(nri["risk_pctl"]), eal=eal_compact(nri["eal_total"]),
                         pop="{:,}".format(c["pop2024"]), np="{:,}".format(nri["population"]), rk=ordinal(c["rank_state_rent2"]),
                         n=s["n_counties"], st=esc(s["name"]))
    )
    out.append(ad_slot("county-top"))

    # ---- FMR table
    rows_fmr = []
    labels = ["Studio (0BR)", "1-bedroom", "2-bedroom", "3-bedroom", "4-bedroom"]
    for i in range(5):
        v = c["fmr"][i]
        ds = (v - st_med[i]) / st_med[i] * 100.0
        dn = (v - nat_med[i]) / nat_med[i] * 100.0
        rows_fmr.append(
            '<tr><th scope="row">{lbl}</th><td class="num"><strong>{v}</strong></td><td class="num">{stm}</td><td class="num">{ds}</td>'
            '<td class="num">{nm}</td><td class="num">{dn}</td><td class="num">{v26}</td><td class="num">{yoy}</td></tr>'.format(
                lbl=labels[i], v=money(v), stm=money(st_med[i]), ds=signed_pct(ds), nm=money(nat_med[i]),
                dn=signed_pct(dn), v26=money(c["fmr26"][i]), yoy=delta_html(c["yoy"][i])
            )
        )
    out.append(
        '<section class="section" aria-labelledby="fmr-h">\n'
        '<h2 id="fmr-h">HUD Fair Market Rents in {name} ({yr})</h2>\n'
        '<p class="sub">Monthly gross rents (rent plus tenant-paid utilities) from HUD\'s {yr} county-level file, compared with the {sn} county median and the national county median across all 3,144 counties. “vs” columns are percentage differences from the median.</p>\n'
        '<div class="table-wrap"><table class="data">'
        '<thead><tr><th scope="col">Bedroom</th><th scope="col" class="num">FY2027 FMR</th><th scope="col" class="num">{sn} county median</th><th scope="col" class="num">vs {sn} median</th><th scope="col" class="num">US county median</th><th scope="col" class="num">vs US median</th><th scope="col" class="num">FY2026 FMR (revised)</th><th scope="col" class="num">FY26→27</th></tr></thead>'
        '<tbody>{rows}</tbody></table></div>\n'
        '<div class="card card-pad" style="margin-top:14px"><h3>HUD FMR area details</h3><dl class="kv">'
        '<dt>HUD FMR area</dt><dd>{area}</dd>'
        '<dt>Area type</dt><dd>{atype}</dd>'
        '<dt>HUD area code</dt><dd class="mono">{code}</dd>'
        '<dt>County FIPS</dt><dd class="mono">{fips}</dd>'
        '<dt>County population (HUD, 2024)</dt><dd>{pop}</dd>'
        '<dt>FEMA NRI county ID</dt><dd class="mono">{nri_id}</dd>'
        '</dl></div>\n'
        '</section>\n'.format(name=esc(c["name"]), yr=FMR_YEAR, sn=esc(s["name"]), rows="".join(rows_fmr),
                              area=esc(c["hud_area"]), atype=("Metropolitan (inside an MSA)" if c["metro"] else "Non-metropolitan"),
                              code=esc(c["hud_area_code"]), fips=c["fips"], pop="{:,}".format(c["pop2024"]), nri_id=esc(nri["nri_id"]))
    )

    # ---- multi-area callout (New England counties)
    if c["n_areas"] > 1:
        ar = []
        for a in c["hud_areas"]:
            used = a["name"] == c["hud_area"]
            ar.append(
                '<tr><td>{nm}{used}</td><td class="num">{towns}</td><td class="num">{pop}</td><td class="num">{f0}</td><td class="num">{f1}</td><td class="num"><strong>{f2}</strong></td><td class="num">{f3}</td><td class="num">{f4}</td></tr>'.format(
                    nm=esc(a["name"]), used=' <span class="badge na">headline</span>' if used else "",
                    towns=a["towns"], pop="{:,}".format(a["pop"]), f0=money(a["fmr"][0]), f1=money(a["fmr"][1]),
                    f2=money(a["fmr"][2]), f3=money(a["fmr"][3]), f4=money(a["fmr"][4])
                )
            )
        out.append(
            '<section class="section" aria-labelledby="multi-h">\n'
            '<h2 id="multi-h">HUD FMR areas covering {name}</h2>\n'
            '<p class="sub">In New England, HUD publishes FMRs for towns, not counties, and this county\'s towns fall in {k} different HUD FMR areas. The headline figures on this page use <strong>{prim}</strong> — the area covering the largest share of the county\'s 2024 population ({pop}) — as HUD\'s own population column reports it. No average is calculated; every area\'s exact FMR is shown below.</p>\n'
            '<div class="table-wrap"><table class="data"><thead><tr><th scope="col">HUD FMR area</th><th scope="col" class="num">Town rows</th><th scope="col" class="num">Population (2024)</th><th scope="col" class="num">0BR</th><th scope="col" class="num">1BR</th><th scope="col" class="num">2BR</th><th scope="col" class="num">3BR</th><th scope="col" class="num">4BR</th></tr></thead><tbody>{rows}</tbody></table></div>\n'
            '</section>\n'.format(name=esc(c["name"]), k=c["n_areas"], prim=esc(c["hud_area"]),
                                  pop="{:,}".format(c["hud_areas"][0]["pop"]), rows="".join(ar))
        )

    if c["reeval"]:
        out.append(
            '<div class="callout warn"><strong>HUD reevaluation pending:</strong> HUD\'s <a href="{url}" rel="noopener">Reevaluation Requests for FY 2027 Fair Market Rents</a> lists {areas} among the areas where FY2026 FMRs remain in effect as of October 1, 2026 while a reevaluation request is pending (survey data due January 8, 2027). The FY2027 amounts shown here come from HUD\'s FY2027 county file; HUD may revise them after the reevaluation. The FY2026 column shows the prior schedule for comparison.</div>\n'.format(
                url=META["reeval_url"], areas=" and ".join("<em>{}</em>".format(esc(a)) for a in c["reeval_areas"]))
        )

    # ---- NRI section
    comp_rows = [
        ("Overall Risk Index", nri["risk_score"], nri["risk_rating"], nri["risk_pctl"], "Composite of expected annual loss, social vulnerability and community resilience."),
        ("Expected Annual Loss (EAL)", nri["eal_score"], nri["eal_rating"], nri["eal_pctl"], "Losses to buildings, people and agriculture expected in an average year."),
        ("Social Vulnerability (SoVI)", nri["sovi_score"], nri["sovi_rating"], nri["sovi_pctl"], "How a community's social and economic characteristics may affect its ability to prepare and recover."),
        ("Community Resilience (RESL)", nri["resl_score"], nri["resl_rating"], nri["resl_pctl"], "A community's ability to absorb, recover from and adapt to hazards."),
    ]
    comp_html = "".join(
        '<tr><th scope="row">{name}</th><td class="num"><strong>{score}</strong></td><td>{badge}</td><td class="num">{pctl}</td><td>{desc}</td></tr>'.format(
            name=n, score=num1(sc), badge=badge(rt), pctl=ordinal(round(pc)), desc=d
        ) for n, sc, rt, pc, d in comp_rows
    )
    eal_b = nri["eal_building"] or 0
    eal_p = nri["eal_population_pe"] or 0
    eal_a = nri["eal_agriculture"] or 0
    eal_t = nri["eal_total"] or 1
    eal_rows = (
        '<tr><th scope="row">Buildings</th><td class="num">{}</td><td class="num">{:.1f}%</td></tr>'
        '<tr><th scope="row">Population (including population-equivalence)</th><td class="num">{}</td><td class="num">{:.1f}%</td></tr>'
        '<tr><th scope="row">Agriculture</th><td class="num">{}</td><td class="num">{:.1f}%</td></tr>'
        '<tr><th scope="row">Total expected annual loss</th><td class="num"><strong>{}</strong></td><td class="num">100%</td></tr>'
    ).format(eal_exact(eal_b), eal_b / eal_t * 100, eal_exact(eal_p), eal_p / eal_t * 100, eal_exact(eal_a), eal_a / eal_t * 100, eal_exact(nri["eal_total"]))

    # hazard table, sorted score desc then NA
    hz_scored = sorted([(code, h) for code, h in c["hazards"].items() if "score" in h], key=lambda x: (-x[1]["score"], HAZ_NAME[x[0]]))
    hz_na = sorted([(code, h) for code, h in c["hazards"].items() if "score" not in h], key=lambda x: HAZ_NAME[x[0]])
    hz_rows = []
    for code, h in hz_scored:
        hz_rows.append(
            '<tr><th scope="row">{}</th><td class="num">{}</td><td>{}</td><td class="num">{}</td><td class="num">{}</td></tr>'.format(
                esc(HAZ_NAME[code]), num1(h["score"]), badge(h["rating"]), eal_compact(h["eal"] or 0),
                ("{:,.1f}/yr".format(h["freq"]) if h["freq"] is not None else "—")
            )
        )
    for code, h in hz_na:
        hz_rows.append(
            '<tr><th scope="row">{}</th><td class="num">—</td><td><span class="badge na">{}</span></td><td class="num">—</td><td class="num">—</td></tr>'.format(
                esc(HAZ_NAME[code]), esc(h.get("status") or "Not Applicable"))
        )
    th_cards = []
    for code, h in top_hazards(c, 4):
        th_cards.append(
            '<div class="stat"><div class="k">{}</div><div class="v">{}</div><div class="n">{} · {} EAL/yr</div></div>'.format(
                esc(HAZ_NAME[code]), esc(h["rating"]), num1(h["score"]), eal_compact(h["eal"] or 0))
        )

    out.append(
        '<section class="section" aria-labelledby="nri-h">\n'
        '<h2 id="nri-h">FEMA National Risk Index for {name} (December 2025)</h2>\n'
        '<p class="sub">FEMA\'s risk profile for this county: overall Risk Index, expected annual loss (EAL), social vulnerability and community resilience, followed by all 18 hazard scores. Scores run from 0 to 100; “percentile” is the county\'s national percentile on the same 3,144-county list.</p>\n'
        '<div class="table-wrap"><table class="data"><thead><tr><th scope="col">Risk component</th><th scope="col" class="num">Score (0–100)</th><th scope="col">Rating</th><th scope="col" class="num">National percentile</th><th scope="col">What it measures</th></tr></thead><tbody>{comp}</tbody></table></div>\n'
        '<h3 style="margin-top:20px">Expected annual loss breakdown</h3>\n'
        '<div class="table-wrap"><table class="data"><thead><tr><th scope="col">EAL component</th><th scope="col" class="num">Dollars per year</th><th scope="col" class="num">Share of total</th></tr></thead><tbody>{eal}</tbody></table></div>\n'
        '<h3 style="margin-top:20px">Highest-scoring hazards</h3>\n'
        '<div class="stat-row">{cards}</div>\n'
        '<h3 style="margin-top:22px">All 18 FEMA hazards — {name}</h3>\n'
        '<div class="table-wrap"><table class="data"><caption>Sorted by hazard risk score (highest first). “Not Applicable” and “Insufficient Data” mean FEMA does not rate that hazard for this county. “Frequency” is FEMA\'s annualized frequency of the hazard event.</caption>'
        '<thead><tr><th scope="col">Hazard</th><th scope="col" class="num">Risk score</th><th scope="col">Risk rating</th><th scope="col" class="num">Expected annual loss</th><th scope="col" class="num">Annual frequency</th></tr></thead>'
        '<tbody>{hrows}</tbody></table></div>\n'
        '<p class="small muted" style="margin-top:8px">{rated} of 18 hazards are rated for this county. <a href="{rel}methodology.html#nri">How to read NRI scores →</a></p>\n'
        '</section>\n'.format(name=esc(c["name"]), comp=comp_html, eal=eal_rows, cards="".join(th_cards), hrows="".join(hz_rows),
                              rated=len(hz_scored), rel=rel)
    )

    # ---- comparisons
    nri_pop = nri["population"] or 1
    eal_pc = nri["eal_total"] / nri_pop
    st_nri_pop = sum(x["nri"]["population"] for x in BY_STATE[c["state"]]) or 1
    st_eal_pc = s["eal_total"] / st_nri_pop
    us_eal_pc = NAT["eal_total"] / NAT["population"]
    cmp_rows = (
        '<tr><th scope="row">2-bedroom FMR ({yr})</th><td class="num"><strong>{c2}</strong></td><td class="num">{sm2}</td><td class="num">{nm2}</td></tr>'
        '<tr><th scope="row">1-bedroom FMR ({yr})</th><td class="num"><strong>{c1}</strong></td><td class="num">{sm1}</td><td class="num">{nm1}</td></tr>'
        '<tr><th scope="row">FEMA NRI overall risk score</th><td class="num"><strong>{cr}</strong></td><td class="num">{sr}</td><td class="num">{nr}</td></tr>'
        '<tr><th scope="row">Expected annual loss per resident</th><td class="num"><strong>{ce}</strong></td><td class="num">{se}</td><td class="num">{ne}</td></tr>'
        '<tr><th scope="row">Population</th><td class="num"><strong>{cp}</strong></td><td class="num">{sp}</td><td class="num">{np}</td></tr>'
    ).format(yr=FMR_YEAR, c2=money(c["fmr"][2]), sm2=money(st_med[2]), nm2=money(nat_med[2]),
             c1=money(c["fmr"][1]), sm1=money(st_med[1]), nm1=money(nat_med[1]),
             cr=num1(nri["risk_score"]), sr=num1(s["risk_mean"]), nr=num1(NAT["risk_mean"]),
             ce=money(eal_pc), se=money(st_eal_pc), ne=money(us_eal_pc),
             cp="{:,}".format(c["pop2024"]), sp="{:,}".format(s["population"]), np="{:,}".format(NAT["population"]))
    out.append(
        '<section class="section" aria-labelledby="cmp-h">\n'
        '<h2 id="cmp-h">How {name} compares with {sn} and the US</h2>\n'
        '<p class="sub">State column: median county 2BR and 1BR FMR, mean county NRI risk score, total state EAL divided by state NRI population, and total population. US column: same calculation across all 3,144 counties. EAL per resident is a RentRiskAtlas calculation (EAL ÷ NRI population).</p>\n'
        '<div class="table-wrap"><table class="data"><thead><tr><th scope="col">Measure</th><th scope="col" class="num">{name}</th><th scope="col" class="num">{sn}</th><th scope="col" class="num">United States</th></tr></thead><tbody>{rows}</tbody></table></div>\n'
        '</section>\n'.format(name=esc(c["name"]), sn=esc(s["name"]), rows=cmp_rows)
    )

    # ---- related counties
    def rel_list(fips_list, valfn):
        lis = []
        for f in fips_list:
            x = BY_FIPS[f]
            cur = ' <span class="badge na">this county</span>' if x["fips"] == c["fips"] else ""
            lis.append('<li><span class="nm"><a href="{rel}{page}">{name}</a> <span class="st">{st}</span>{cur}</span><span class="val">{v}</span></li>'.format(
                rel=rel, page=esc(x["page"]), name=esc(x["name"]), st=esc(x["state"]), cur=cur, v=valfn(x)))
        return '<ul class="rank-list">{}</ul>'.format("".join(lis))

    out.append(
        '<section class="section" aria-labelledby="rel-h">\n'
        '<h2 id="rel-h">Related counties in {sn}</h2>\n'
        '<div class="grid grid-2">\n'
        '<div class="card card-pad"><h3>Highest 2-bedroom FMR in {sn}</h3>{a}</div>\n'
        '<div class="card card-pad"><h3>Highest FEMA risk score in {sn}</h3>{b}</div>\n'
        '</div>\n'
        '<p style="margin-top:10px"><a href="../states/{slug}.html#allcounties">See all {n} counties in {sn} →</a></p>\n'
        '</section>\n'.format(sn=esc(s["name"]), slug=s["slug"], n=s["n_counties"],
                              a=rel_list(s["top_rent"], lambda x: money(x["fmr"][2])),
                              b=rel_list(s["top_risk"][:5], lambda x: num1(x["nri"]["risk_score"])))
    )

    # ---- checklist
    out.append(
        '<section class="section" aria-labelledby="check-h">\n'
        '<h2 id="check-h">Before you rent in {name}: quick checklist</h2>\n'
        '<p class="sub">Two baseline checks come first, then this county\'s four highest-scoring FEMA hazards with its actual scores, and a note on lease forms.</p>\n'
        '{list}\n'
        '</section>\n'.format(name=esc(c["name"]), list=county_checklist_html(c))
    )

    out.append(related_tools_html(rel))
    out.append(source_note_html(rel))
    out.append('</div>\n')

    ld = [breadcrumb_jsonld([("Home", ""), ("States", "states/"), (s["name"], "states/{}.html".format(s["slug"])), (c["name"], "counties/{}.html".format(c["slug"]))], "counties/{}.html".format(c["slug"]))]
    page = layout(title, desc, "counties/{}.html".format(c["slug"]), 1, "\n".join(out), active="counties", jsonld_blocks=ld)
    write("counties/{}.html".format(c["slug"]), page)


# --------------------------------------------------------------------------- prose pages

def build_about():
    title = "About RentRiskAtlas | US County Rent & Hazard Data Project"
    desc = "Independent US county database: HUD Fair Market Rents (FY2027) and FEMA National Risk Index (Dec 2025) for 3,144 counties. Not affiliated with HUD or FEMA."
    assert 55 <= len(title) <= 65, (len(title), title)
    assert 140 <= len(desc) <= 160, (len(desc), desc)

    body = (
        breadcrumb_html([("Home", "./"), ("About", None)], "")
        + '<div class="page-head"><div class="container"><h1>About RentRiskAtlas</h1>'
        '<p class="lead">A free, independent, searchable database that puts two U.S. federal datasets side by side for every county-level jurisdiction in the 50 states and DC: HUD Fair Market Rents and FEMA\'s National Risk Index.</p></div></div>\n'
        '<div class="container narrow">\n'
        '<div class="prose" style="margin-top:18px">\n'
        '<h2>What this site is</h2>\n'
        '<p>RentRiskAtlas was built to answer two questions a renter, mover, landlord, housing counselor, planner or researcher often has to look up in two different places: <strong>what does HUD consider a fair market rent in this county?</strong> and <strong>how exposed is this county to natural hazards?</strong> The site joins the two by 5-digit county FIPS code — {n:,} counties matched to {n:,} FEMA NRI county records, with zero unmatched — and presents them in a fast searchable table, 51 state summaries and {f} county profiles.</p>\n'
        '<h2>What you can do here</h2>\n'
        '<ul>\n'
        '  <li><strong>Search, filter and compare all {n:,} counties</strong> on the <a href="./">home page</a>: filter by state, FEMA risk rating or 2-bedroom rent range, sort by rent, risk score, expected annual loss or population, and tick up to four counties to compare them side by side.</li>\n'
        '  <li><strong>Open a state hub</strong> (50 states + DC) for state median and average rents by bedroom, highest and lowest rent counties, largest year-over-year changes, highest-risk counties, leading hazards and a data-driven renter checklist.</li>\n'
        '  <li><strong>Read a county profile</strong> ({f} featured counties, at least one per state) with a full HUD FMR table, state and national comparisons, FEMA NRI components, all 18 hazard scores and a checklist tied to that county\'s top hazards.</li>\n'
        '  <li><strong>Download the data</strong> as <a href="data/counties-full.json">JSON</a> (all counties, all fields) or inspect the build scripts in the <a href="https://github.com/2chil/RentRiskAtlas" rel="noopener">GitHub repository</a>.</li>\n'
        '</ul>\n'
        '<h2>Data at a glance</h2>\n'
        '<div class="table-wrap"><table class="data"><thead><tr><th scope="col">Dataset</th><th scope="col">Publisher</th><th scope="col">Vintage</th><th scope="col">What it provides</th></tr></thead><tbody>'
        '<tr><td><a href="{fmr_page}" rel="noopener">Fair Market Rents (FMR)</a></td><td>U.S. Department of Housing and Urban Development (HUD), Office of Policy Development and Research</td><td>FY2027, effective October 1, 2026 (file <code>FY27_FMRs.xlsx</code>); FY2026 revised file for comparison</td><td>40th-percentile gross rent for 0–4 bedroom units by HUD FMR area / non-metro county</td></tr>'
        '<tr><td><a href="{nri_page}" rel="noopener">National Risk Index (NRI)</a></td><td>Federal Emergency Management Agency (FEMA)</td><td>v1.20, December 2025 (<code>NRI_Table_Counties.csv</code>)</td><td>Overall risk score and rating, expected annual loss, social vulnerability, community resilience and 18 hazard scores per county</td></tr>'
        '</tbody></table></div>\n'
        '<h2>What RentRiskAtlas is not</h2>\n'
        '<ul>\n'
        '  <li><strong>Not a government website.</strong> RentRiskAtlas is an independent publication. It is not affiliated with, endorsed by, or sponsored by HUD, FEMA, or any other government agency. HUD and FEMA logos and seals are not used.</li>\n'
        '  <li><strong>Not a market-rent quote.</strong> A Fair Market Rent is HUD\'s 40th-percentile benchmark used for Housing Choice Voucher payment standards and certain program rent ceilings. It is not an asking rent, a median rent, or a prediction of what any unit will cost.</li>\n'
        '  <li><strong>Not a forecast or an insurance rate.</strong> FEMA\'s National Risk Index is a relative, baseline index built from historical data. It is not a prediction of the next disaster and is not used to set insurance premiums.</li>\n'
        '  <li><strong>Not legal, financial, insurance, or rental advice.</strong> Read the <a href="terms.html">terms and disclaimer</a> before relying on any figure.</li>\n'
        '</ul>\n'
        '<h2>How the site is built</h2>\n'
        '<p>Every figure is read directly from the federal source files by Python scripts in the repository — no manual entry, no estimates, no synthetic data. The scripts download the files, aggregate HUD\'s county and New England town rows to county-equivalents by FIPS code, match them to FEMA\'s county records, run integrity checks (3,144 of 3,144 counties matched, no missing core values, spot checks against the source files) and generate every page as static HTML plus a sharded JSON search index. If HUD or FEMA publishes a new file, the entire site can be rebuilt with one command. Details: <a href="methodology.html">Methodology &amp; data sources</a>.</p>\n'
        '<h2>How to cite</h2>\n'
        '<p class="small">RentRiskAtlas (2026). <em>US County Rent &amp; Natural Hazard Risk Database</em> [FY2027 HUD Fair Market Rents; FEMA National Risk Index v1.20, December 2025]. {url}</p>\n'
        '<p class="small">Primary sources: U.S. Department of Housing and Urban Development, FY 2027 Fair Market Rents, County Level Data (FY27_FMRs.xlsx), effective October 1, 2026, <a href="{fmr_url}" rel="noopener">{fmr_url}</a>; Federal Emergency Management Agency, National Risk Index v1.20 (December 2025), NRI_Table_Counties.csv, <a href="{nri_url}" rel="noopener">{nri_url}</a>.</p>\n'
        '<h2>Corrections and contact</h2>\n'
        '<p>Found a value that does not match the source file? Open an issue in the <a href="https://github.com/2chil/RentRiskAtlas" rel="noopener">GitHub repository</a> with the county FIPS code and the source file you checked. The repository also holds the build scripts and the exact file versions used for this build ({date}).</p>\n'
        '<p class="small muted" style="margin-top:22px">Build date: {date}. Data retrieved: {date}.</p>\n'
        '</div>\n'
        '</div>\n'
    ).format(n=META["counties"], f=META["featured_counties"], fmr_page=META["fmr_page"], nri_page=META["nri_page"],
             url=esc(SITE_URL), fmr_url=META["fmr_url"], nri_url=META["nri_url"], date=BUILD_DATE_HUMAN)
    ld = [breadcrumb_jsonld([("Home", ""), ("About", "about.html")], "about.html")]
    write("about.html", layout(title, desc, "about.html", 0, body, active="about", jsonld_blocks=ld))


def build_methodology():
    title = "Methodology: HUD Fair Market Rents & FEMA NRI | RentRiskAtlas"
    desc = "How RentRiskAtlas builds county rent and hazard data: HUD FY2027 Fair Market Rents, FEMA National Risk Index v1.20, FIPS matching, aggregation and limits."
    assert 55 <= len(title) <= 65, (len(title), title)
    if not (140 <= len(desc) <= 160):
        desc = "How RentRiskAtlas builds county rent and hazard data: HUD FY2027 Fair Market Rents, FEMA National Risk Index v1.20, FIPS matching, aggregation rules, limits and sources."
    assert 140 <= len(desc) <= 160, (len(desc), desc)

    multi = [BY_FIPS[f] for f in META["counties_multi_area"]]
    multi_rows = "".join(
        '<tr><td>{name}, {st}</td><td class="num">{k}</td><td>{areas}</td></tr>'.format(
            name=esc(c["name"]), st=c["state"], k=c["n_areas"], areas=esc("; ".join(a["name"] for a in c["hud_areas"])))
        for c in multi
    )
    reeval_names = ", ".join(META["county_names_reeval"])
    # spot checks (verified from the raw source files by scripts/verify_output.py)
    spot_fips = ["06037", "17031", "48201"]
    spot_rows = "".join(
        '<tr><td>{name}, {st}</td><td class="mono">{fips}</td><td class="num">{r2}</td><td class="num">{r2_26}</td><td class="num">{rs}</td><td>{rr}</td><td class="num">{eal}</td></tr>'.format(
            name=esc(BY_FIPS[f]["name"]), st=BY_FIPS[f]["state"], fips=f, r2=money(BY_FIPS[f]["fmr"][2]),
            r2_26=money(BY_FIPS[f]["fmr26"][2]), rs=num1(BY_FIPS[f]["nri"]["risk_score"]), rr=esc(BY_FIPS[f]["nri"]["risk_rating"]),
            eal=eal_exact(BY_FIPS[f]["nri"]["eal_total"])
        ) for f in spot_fips
    )

    body = (
        breadcrumb_html([("Home", "./"), ("Methodology", None)], "")
        + '<div class="page-head"><div class="container"><h1>Methodology &amp; Data Sources</h1>'
        '<p class="lead">Exactly which federal files this site uses, how every value is read, matched and aggregated, what is calculated here rather than published by the agencies, and the limits you should keep in mind.</p></div></div>\n'
        '<div class="container narrow"><div class="prose" style="margin-top:18px">\n'
        '<h2 id="summary">1. Sources at a glance</h2>\n'
        '<div class="table-wrap"><table class="data"><thead><tr><th scope="col">Dataset</th><th scope="col">File</th><th scope="col">Vintage</th><th scope="col">Retrieved</th><th scope="col">Rows / coverage</th></tr></thead><tbody>'
        '<tr><td>HUD Fair Market Rents — county level</td><td><a href="{fmr_url}" rel="noopener">FY27_FMRs.xlsx</a> (<a href="{fmr_page}" rel="noopener">dataset page</a>)</td><td>FY2027, effective {fmr_eff} (notice 91 FR 56156, Sept. 1, 2026)</td><td>{date}</td><td>{rows:,} rows (all states &amp; territories, including one row per New England town) → 3,144 county-equivalents in the 50 states + DC</td></tr>'
        '<tr><td>HUD Fair Market Rents — prior year comparison</td><td><a href="{prev_url}" rel="noopener">FY26_FMRs_revised.xlsx</a></td><td>FY2026, revised {prev_eff}</td><td>{date}</td><td>{rows:,} rows → 3,144 county-equivalents</td></tr>'
        '<tr><td>FEMA National Risk Index — counties</td><td><a href="{nri_url}" rel="noopener">NRI_Table_Counties.csv</a> in NRI_Table_Counties.zip (<a href="{nri_page}" rel="noopener">OpenFEMA NRI page</a>)</td><td>v1.20, December 2025</td><td>{date}</td><td>3,232 county rows (56 states/territories) → 3,144 in the 50 states + DC</td></tr>'
        '</tbody></table></div>\n'
        '<p class="small muted">HUD builds its FMRs for HUD FMR areas (metropolitan areas, HUD metro subdivisions and non-metropolitan counties) rather than for counties as such; the county workbook lists one row per county outside New England and one row per town inside it. FEMA\'s NRI uses county-equivalents, including Connecticut\'s nine planning regions and Virginia\'s independent cities.</p>\n'

        '<h2 id="hud">2. HUD Fair Market Rents (FY2027)</h2>\n'
        '<h3>What an FMR is</h3>\n'
        '<p>Fair Market Rents are HUD\'s estimates of the <strong>40th-percentile gross rent</strong> (rent plus tenant-paid utilities) for standard-quality units recently rented in an area (24 CFR 888.113). They are used to set Housing Choice Voucher payment standards, initial renewal rents for some project-based Section 8 contracts, HOME and Continuum of Care rent ceilings, and public housing flat rents. An FMR is not a median rent, not an asking rent, and not what any particular tenant pays. It is also not comparable with the Census Bureau\'s median gross rent.</p>\n'
        '<h3>How county values are formed</h3>\n'
        '<ul>\n'
        '  <li><strong>Rows in the file:</strong> FY27_FMRs.xlsx contains {rows:,} data rows. Territory rows (Puerto Rico, U.S. Virgin Islands, American Samoa, Guam, Northern Mariana Islands — 84 rows) are excluded because this site covers the 50 states and DC.</li>\n'
        '  <li><strong>One non-county artifact row:</strong> the file contains a row named “Sullivan part” with FIPS 2905699999 (“Sullivan city part of Crawford County”, St. Louis MO-IL HUD Metro FMR Area, 927 residents). It is not a county row — Sullivan County, Missouri is FIPS 29211 and has its own “Sullivan County” row — so it is excluded. After these exclusions 4,679 rows remain and aggregate to <strong>3,144 county-equivalents</strong> (identical to the count of FEMA county records for the 50 states + DC).</li>\n'
        '  <li><strong>County FIPS:</strong> the first five digits of HUD\'s <code>fips</code> column (state + county code). Outside New England each county is one row. In Connecticut, Maine, Massachusetts, New Hampshire, Rhode Island and Vermont the file is town-level; all towns in a county are grouped by that five-digit code.</li>\n'
        '  <li><strong>Counties spanning several HUD FMR areas ({k} counties, all in New England):</strong> the <em>headline</em> FMR is taken from the HUD FMR area covering the largest share of the county\'s population — computed by summing HUD\'s own <code>pop2024</code> column for the towns in each area. No average or estimate is calculated. Every sub-area and its exact FMR is listed on the county page. This affects: {multi_names}.</li>\n'
        '  <li><strong>Small Area FMRs (SAFMRs):</strong> HUD also publishes ZIP-code-level SAFMRs for certain metropolitan areas. They are a separate file and are not used here. In SAFMR areas a voucher payment standard is set by ZIP code, not by these county-level FMRs.</li>\n'
        '</ul>\n'
        '<div class="table-wrap"><table class="data"><caption>Counties whose towns span more than one HUD FMR area — headline area used on this site</caption><thead><tr><th scope="col">County</th><th scope="col" class="num">HUD areas</th><th scope="col">HUD FMR areas</th></tr></thead><tbody>{multi_rows}</tbody></table></div>\n'
        '<h3>FY2026 comparison</h3>\n'
        '<p>The “FY26” column uses HUD\'s revised FY2026 file (FY26_FMRs_revised.xlsx, revised May 21, 2026). The change shown is the FY2027 FMR for the same county and HUD area minus the FY2026 value, divided by the FY2026 value. HUD\'s FY2026 revised workbook has a malformed document timestamp; the build script repairs the copy in memory before reading it and never alters the original file.</p>\n'
        '<h3>Reevaluation requests and “in effect” FMRs</h3>\n'
        '<p>HUD\'s <a href="{reeval_url}" rel="noopener">Reevaluation Requests for FY 2027 Fair Market Rents</a> (as of October 1, 2026) lists 12 FMR areas, plus two ZIP codes in Grafton County, NH, where <strong>FY2026 FMRs remain in effect</strong> while a reevaluation request is pending (survey data due January 8, 2027): Davenport-Moline-Rock Island IA-IL MSA; Erie PA MSA; Madison WI HUD Metro FMR Area; Merrimack County NH; Milwaukee-Waukesha WI MSA; Oxnard-Thousand Oaks-Ventura CA HUD Metro FMR Area; Pinehurst-Southern Pines NC MSA; Portsmouth-Rochester NH HUD Metro FMR Area; San Luis Obispo-Paso Robles-Arroyo Grande CA MSA; San Jose-Sunnyvale-Santa Clara CA HUD Metro FMR Area; Santa Ana-Anaheim-Irvine CA HUD Metro FMR Area; Santa Maria-Santa Barbara CA MSA. {k_re} counties whose HUD area(s) match these areas are flagged on their state and county pages: {reeval_names}. The FY2027 amounts displayed come from HUD\'s FY2027 county file; the FY2026 column shows the prior schedule. The two ZIP-code exceptions in Grafton County, NH are not separately displayed because the site is county-level.</p>\n'

        '<h2 id="nri">3. FEMA National Risk Index (December 2025, v1.20)</h2>\n'
        '<p>The <a href="{nri_page}" rel="noopener">National Risk Index</a> is FEMA\'s baseline measure of natural hazard risk for U.S. counties and census tracts. This site uses the county table (NRI_Table_Counties.csv, 3,232 rows for 56 states and territories; 3,144 rows for the 50 states and DC).</p>\n'
        '<ul>\n'
        '  <li><strong>Hazards (18):</strong> avalanche, coastal flooding, cold wave, drought, earthquake, hail, heat wave, hurricane, ice storm, inland flooding, landslide, lightning, strong wind, tornado, tsunami, volcanic activity, wildfire and winter weather.</li>\n'
        '  <li><strong>Overall Risk Index:</strong> a composite of Expected Annual Loss (EAL), Social Vulnerability (SoVI) and Community Resilience (RESL). Each component has its own score (0–100), rating and national percentile in the file, which are shown directly.</li>\n'
        '  <li><strong>Ratings:</strong> FEMA\'s five categories — Very Low, Relatively Low, Relatively Moderate, Relatively High, Very High — plus <em>Not Applicable</em> and <em>Insufficient Data</em>. This site treats the latter two as “not rated” and never converts them to zero.</li>\n'
        '  <li><strong>Hazard fields used:</strong> <code>{{CODE}}_RISKS</code> (risk score), <code>{{CODE}}_RISKR</code> (risk rating), <code>{{CODE}}_EALT</code> (expected annual loss, $/year) and <code>{{CODE}}_AFREQ</code> (annualized frequency).</li>\n'
        '  <li><strong>No modification:</strong> NRI scores, ratings, percentiles and dollar values are copied from the file; the only transformation is formatting (e.g. rounding to one decimal for display, compact dollars such as $7.60B).</li>\n'
        '</ul>\n'
        '<div class="callout"><strong>Required FEMA notice:</strong> “This product uses the Federal Emergency Management Agency\'s National Risk Index dataset API or downloadable datasets but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency\'s website(s).”</div>\n'
        '<p class="small muted">Citation: Federal Emergency Management Agency, <em>National Risk Index</em>, v1.20 (December 2025), county dataset NRI_Table_Counties.csv, <a href="{nri_url}" rel="noopener">{nri_url}</a>, retrieved {date}.</p>\n'

        '<h2 id="match">4. Matching and validation</h2>\n'
        '<ul>\n'
        '  <li><strong>Exact FIPS match:</strong> HUD and FEMA records are joined on the 5-digit county FIPS code. All 3,144 FEMA county records matched exactly one HUD county-equivalent; there were zero unmatched records on either side.</li>\n'
        '  <li><strong>No missing core values:</strong> Fair Market Rents for 0–4 bedrooms, HUD population, and the NRI overall risk score, rating, percentile, EAL and its components, social vulnerability and resilience are present for every county (0 blank values across 3,144 counties).</li>\n'
        '  <li><strong>Spot checks against the raw files:</strong> the build verification script re-opens the source workbook and CSV and compares three counties field by field with the generated dataset and HTML. Example results:</li>\n'
        '</ul>\n'
        '<div class="table-wrap"><table class="data"><thead><tr><th scope="col">County</th><th scope="col">FIPS</th><th scope="col" class="num">FY2027 2BR FMR</th><th scope="col" class="num">FY2026 2BR FMR</th><th scope="col" class="num">NRI risk score</th><th scope="col">Rating</th><th scope="col" class="num">EAL / yr</th></tr></thead><tbody>{spot_rows}</tbody></table></div>\n'

        '<h2 id="calculated">5. What RentRiskAtlas calculates (and what comes straight from the source)</h2>\n'
        '<div class="table-wrap"><table class="data"><thead><tr><th scope="col">Value</th><th scope="col">Origin</th></tr></thead><tbody>'
        '<tr><td>FMR 0–4BR; FY2026 FMR; NRI scores, ratings, percentiles, EAL, SoVI, RESL, 18 hazard scores</td><td>Copied from HUD / FEMA files (no adjustment)</td></tr>'
        '<tr><td>Percentage change FY2026 → FY2027</td><td>Calculated: (FY2027 − FY2026) ÷ FY2026 × 100</td></tr>'
        '<tr><td>State median, state average, US county median and US average FMR</td><td>Calculated as simple (unweighted) statistics across county headline FMRs. They are <strong>not</strong> population-weighted and are not official HUD state figures.</td></tr>'
        '<tr><td>“vs state median”, “vs US median”</td><td>Calculated percentage difference between the county FMR and the corresponding median above.</td></tr>'
        '<tr><td>2BR rent percentile</td><td>Calculated: share of the 3,144 county 2-bedroom FMRs that are lower than the county\'s value.</td></tr>'
        '<tr><td>State hazard statistics (mean score, Relatively High+ counts, highest county, top hazards)</td><td>Calculated from FEMA\'s county hazard risk scores and ratings; counties without a score for a hazard are excluded from that hazard\'s state statistic.</td></tr>'
        '<tr><td>Expected annual loss per resident (comparison section)</td><td>Calculated: total NRI EAL ÷ NRI population (county, state or US).</td></tr>'
        '<tr><td>Featured county pages (150)</td><td>Selection rule: every state and DC contributes its most populous county, its highest EAL-per-resident county and its highest 2-bedroom FMR county; remaining places are filled by 2024 population.</td></tr>'
        '</tbody></table></div>\n'

        '<h2 id="limits">6. Limits and responsible use</h2>\n'
        '<ul>\n'
        '  <li><strong>An FMR is not a market rent.</strong> It is a 40th-percentile program benchmark; actual asking rents in a metro can be far above or below it. Counties inside the same HUD FMR area share the same FMR values.</li>\n'
        '  <li><strong>County headlines for multi-area counties</strong> use one HUD area (the largest population share), not an average. Read the all-areas table on those county pages before comparing them with neighbours.</li>\n'
        '  <li><strong>State and national medians are county-based, not population-weighted.</strong> A state with many small counties can look different from a population-weighted average. The tables say so wherever they appear.</li>\n'
        '  <li><strong>NRI is a relative baseline index</strong> built largely from historical loss records, and its overall scores track population and building value. A small county with a high score is not necessarily more dangerous per person, and a low score is not a guarantee. NRI is not a forecast, a regulatory determination, or an insurance rate.</li>\n'
        '  <li><strong>Vintage:</strong> FMRs are FY2027, effective October 1, 2026, and may be revised by HUD; NRI is the December 2025 release (v1.20). Both are point-in-time snapshots.</li>\n'
        '  <li><strong>Not advice.</strong> Nothing here is legal, financial, insurance, or rental advice.</li>\n'
        '</ul>\n'

        '<h2 id="updates">7. Update schedule and rebuild</h2>\n'
        '<p>HUD publishes a new Fair Market Rent schedule each year before October 1 (and occasionally revises an area during the year); FEMA updates the National Risk Index periodically (this build uses the December 2025 v1.20 release). When a new file is published, the site is rebuilt from the new file with one command — <code>bash build.sh</code> — which downloads the official files, regenerates the dataset, rebuilds every page and runs the integrity checks. Build date: {date}. Raw source files are not committed to the repository; the scripts fetch them from the official URLs listed below.</p>\n'

        '<h2 id="sources">8. Source URLs and licences</h2>\n'
        '<ul>\n'
        '  <li>HUD, Fair Market Rents (40th Percentile Rents): <a href="{fmr_page}" rel="noopener">{fmr_page}</a> · FY2027 county file: <a href="{fmr_url}" rel="noopener">{fmr_url}</a> · FY2026 revised file: <a href="{prev_url}" rel="noopener">{prev_url}</a> · FY2027 notice: <a href="https://www.federalregister.gov/documents/2026/09/01/2026-17891" rel="noopener">91 FR 56156</a> · methodology: <a href="https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27-Public-FMR-Methodology.pdf" rel="noopener">FY27-Public-FMR-Methodology.pdf</a>.</li>\n'
        '  <li>FEMA, National Risk Index: <a href="{nri_page}" rel="noopener">{nri_page}</a> · county table: <a href="{nri_url}" rel="noopener">{nri_url}</a> · data dictionary and metadata are included in the zip.</li>\n'
        '  <li><strong>Licence:</strong> both datasets are U.S. federal government works in the public domain (HUD website content is generally public domain; FEMA NRI is a U.S. Government work). HUD and FEMA do not endorse this site or anything derived from their data. This site does not use any agency seal or logo and does not imply endorsement.</li>\n'
        '</ul>\n'
        '<p class="small muted" style="margin-top:22px">Build date {date}. Data retrieved {date}. RentRiskAtlas is an independent publication, not affiliated with HUD, FEMA, or any government agency.</p>\n'
        '</div></div>\n'
    ).format(fmr_url=META["fmr_url"], fmr_page=META["fmr_page"], fmr_eff=META["fmr_effective"], date=BUILD_DATE_HUMAN,
             rows=META["fmr_rows"], prev_url=META["prev_fmr_url"], prev_eff="May 21, 2026", nri_url=META["nri_url"],
             nri_page=META["nri_page"], k=len(multi), multi_names=", ".join("{}, {}".format(c["name"], c["state"]) for c in multi),
             multi_rows=multi_rows, reeval_url=META["reeval_url"], k_re=len(META["counties_reeval"]),
             reeval_names=esc(reeval_names), spot_rows=spot_rows)
    ld = [breadcrumb_jsonld([("Home", ""), ("Methodology", "methodology.html")], "methodology.html")]
    write("methodology.html", layout(title, desc, "methodology.html", 0, body, active="methodology", jsonld_blocks=ld))


def build_privacy():
    title = "Privacy Policy: Consent-Based Analytics, No Ads | RentRiskAtlas"
    desc = "RentRiskAtlas privacy policy: no accounts, no ads. Google Analytics 4 runs only if you accept cookies (Consent Mode v2, denied by default). Hosting explained."
    assert 55 <= len(title) <= 65, (len(title), title)
    if not (140 <= len(desc) <= 160):
        desc = "RentRiskAtlas privacy policy: no accounts, no ads. Google Analytics 4 only after you accept cookies (Consent Mode v2, denied by default). Hosting explained."
    assert 140 <= len(desc) <= 160, (len(desc), desc)
    body = (
        breadcrumb_html([("Home", "./"), ("Privacy", None)], "")
        + '<div class="page-head"><div class="container"><h1>Privacy Policy</h1><p class="lead">Last updated: {date}</p></div></div>\n'.format(date=BUILD_DATE_HUMAN)
        + '<div class="container narrow"><div class="prose" style="margin-top:18px">\n'
        '<h2>The short version</h2>\n'
        '<p>RentRiskAtlas is a static website. <strong>It does not have accounts, shows no advertising, does not sell or share personal information, and does not collect personal details.</strong> You do not need to sign in or enter any personal details to use any part of the site. With your consent only, we use Google Analytics 4 to count page visits — consent is denied by default (see <a href="#cookies">Cookies, analytics and Consent Mode v2</a>).</p>\n'
        '<h2>What happens when you use the site</h2>\n'
        '<ul>\n'
        '  <li><strong>Static pages and data files:</strong> every page and data file (including the county search JSON) is a plain file served from GitHub Pages (GitHub, Inc.). Your browser downloads it directly; no application server of ours receives your request, and the county search runs entirely in your browser.</li>\n'
        '  <li><strong>Hosting logs:</strong> like any website host, GitHub may record standard technical request data (such as IP address, browser type, time of request) to operate and secure its service. That is governed by GitHub\'s own privacy statement; RentRiskAtlas does not receive or keep those logs.</li>\n'
        '  <li><strong>County explorer searches:</strong> what you search, filter, sort or compare on the <a href="./">county explorer</a> runs only in your browser. While you are on the explorer the current filter is kept in the page address (for example <code>?st=TX&amp;q=Harris</code>) so the view can be bookmarked; the query string is never sent to Google Analytics because the analytics configuration uses the page path only (see below).</li>\n'
        '  <li><strong>Cookies and local storage:</strong> the site sets no cookies of its own. Your consent choice (<code>granted</code> or <code>denied</code>) is saved in your browser\'s local storage under the key <code>rentriskatlas_consent</code> so the banner is not shown on every page. If you accept analytics, Google Analytics sets its own first-party cookies (<code>_ga</code>, <code>_ga_*</code>).</li>\n'
        '  <li><strong>Downloaded data:</strong> the dataset files are public; downloading one leaves no record with us.</li>\n'
        '</ul>\n'
        '<h2 id="cookies">Cookies, analytics and Consent Mode v2</h2>\n'
        '<p>RentRiskAtlas uses <strong>Google Analytics 4</strong> (measurement ID <code>G-MY6WX80BKC</code>) only to understand how many people visit the pages and which pages are used. Google Consent Mode v2 is set to <strong>denied</strong> by default (<code>analytics_storage: denied</code>, plus ad storage, ad user data and ad personalization set to denied). Nothing is measured until you press <strong>Accept</strong> in the cookie banner; if you decline, no analytics cookies are set and no analytics hit is sent.</p>\n'
        '<p>If you accept, Google Analytics receives a page view for the page you open. The address is sent <strong>without the query string or fragment</strong> — the analytics configuration sets <code>page_location</code> to the page path only, so county search terms, state/rent filters and anything else you typed are never included. Alongside the page path, Google receives the page title, the referring page, browser and device information and an approximate location derived from your IP address. Enhanced measurement is turned off, so no scroll, outbound-click, file-download or site-search events are collected, and RentRiskAtlas fires no custom events. Pumping the county explorer, downloading the public JSON dataset and the pages you visit in your browser send nothing beyond that page view.</p>\n'
        '<p>Your choice is stored in your browser\'s <code>localStorage</code> under <code>rentriskatlas_consent</code> (<code>granted</code> or <code>denied</code>). You can change or withdraw it at any time with the <strong>Cookie settings</strong> link in the footer, or clear the analytics cookies in your browser\'s site-data controls. Google\'s handling of data is described in the <a href="https://policies.google.com/privacy" rel="noopener">Google Privacy Policy</a>.</p>\n'
        '<p>The site currently shows no advertising and includes no advertising, pixel or social-media tracking script. Advertising space on the layout is reserved but empty today. If advertising (for example Google AdSense) is added after approval, this policy will be updated before it is enabled, with the provider\'s cookie and data details and any choices available to you.</p>\n'
        '<h2>External links</h2>\n'
        '<p>Pages link to external sites such as huduser.gov, fema.gov, floodsmart.gov, ready.gov, github.com and related tools (LeaseOrbit, StormOrbit). Once you follow such a link, the destination site\'s own privacy policy applies; this policy covers only RentRiskAtlas.</p>\n'
        '<h2>Children</h2>\n'
        '<p>The site is general-audience public data and does not knowingly collect any information from anyone, including children.</p>\n'
        '<h2>Changes</h2>\n'
        '<p>Material changes to this policy will be published on this page with a new “last updated” date.</p>\n'
        '<h2>Questions</h2>\n'
        '<p>Because the site collects no personal details, there is no personal profile to access, correct or delete. For general questions or corrections you can open an issue in the <a href="https://github.com/2chil/RentRiskAtlas" rel="noopener">GitHub repository</a>.</p>\n'
        '</div></div>\n'
    )
    ld = [breadcrumb_jsonld([("Home", ""), ("Privacy", "privacy.html")], "privacy.html")]
    write("privacy.html", layout(title, desc, "privacy.html", 0, body, jsonld_blocks=ld))


def build_terms():
    title = "Terms of Use, Data Disclaimer & Licences | RentRiskAtlas"
    desc = "RentRiskAtlas terms: general information only, not advice, no warranty, and not endorsed by HUD, FEMA or any government agency. Data licences explained."
    assert 55 <= len(title) <= 65, (len(title), title)
    if not (140 <= len(desc) <= 160):
        desc = "RentRiskAtlas terms of use: general information only, not advice, no warranty, and independent of and not endorsed by HUD, FEMA or any government agency. Data licences explained."
    assert 140 <= len(desc) <= 160, (len(desc), desc)
    body = (
        breadcrumb_html([("Home", "./"), ("Terms", None)], "")
        + '<div class="page-head"><div class="container"><h1>Terms of Use &amp; Data Disclaimer</h1><p class="lead">Last updated: {date}</p></div></div>\n'.format(date=BUILD_DATE_HUMAN)
        + '<div class="container narrow"><div class="prose" style="margin-top:18px">\n'
        '<h2>1. Informational purpose only</h2>\n'
        '<p>RentRiskAtlas provides data and general information about U.S. Fair Market Rents and natural hazard risk for educational and research purposes. Nothing on this site is legal, financial, insurance, real-estate, tax or rental advice, and it is not a substitute for advice from a qualified professional. Do not rely on this site alone when signing a lease, choosing insurance cover, or making a property or financial decision.</p>\n'
        '<h2>2. No government affiliation or endorsement</h2>\n'
        '<p>RentRiskAtlas is an independent publication. It is not affiliated with, endorsed by, or sponsored by the U.S. Department of Housing and Urban Development (HUD), the Federal Emergency Management Agency (FEMA), or any other government agency. HUD and FEMA do not vouch for the data or analyses derived from their data after retrieval from their websites. The site does not use any agency seal or logo.</p>\n'
        '<div class="callout"><strong>FEMA notice:</strong> “This product uses the Federal Emergency Management Agency\'s National Risk Index dataset API or downloadable datasets but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency\'s website(s).”</div>\n'
        '<h2>3. Accuracy and “as is” basis</h2>\n'
        '<p>The site is provided “as is” and “as available”, without warranties of any kind, express or implied, including merchantability, fitness for a particular purpose and non-infringement. We aim to reproduce the official source files accurately and describe every calculation in the <a href="methodology.html">methodology</a>, but we do not warrant that the site is complete, current or error-free. Source agencies may revise their data. Always verify figures against the official HUD and FEMA sources linked on every page before relying on them.</p>\n'
        '<h2>4. What the figures mean — and do not mean</h2>\n'
        '<p>Fair Market Rents are HUD program benchmarks (40th-percentile gross rents), not market rents, and FEMA\'s National Risk Index is a relative baseline index, not a forecast or an insurance rate. State and national medians, year-over-year changes, percentiles and expected-annual-loss-per-resident figures are calculations made by RentRiskAtlas from the county-level data and are labelled as such.</p>\n'
        '<h2>5. Source data and licences</h2>\n'
        '<p>HUD Fair Market Rents and FEMA National Risk Index files are U.S. federal government works in the public domain. Source datasets remain subject to their publishers\' terms and citation requests; the required FEMA notice and HUD attribution appear throughout the site. The site\'s own compilation, design, text and build scripts may not be misrepresented as official government output, and the data may not be presented in a way that suggests HUD or FEMA endorsement.</p>\n'
        '<h2>6. Limitation of liability</h2>\n'
        '<p>To the fullest extent permitted by law, RentRiskAtlas and its publisher are not liable for any direct, indirect, incidental, special, consequential or punitive loss or damage arising from your use of, or inability to use, this site or its data.</p>\n'
        '<h2>7. External links</h2>\n'
        '<p>Links to third-party sites and tools (including LeaseOrbit and StormOrbit) are provided for convenience. We do not control and are not responsible for their content, products or privacy practices.</p>\n'
        '<h2>8. Changes</h2>\n'
        '<p>These terms may be updated from time to time; the “last updated” date at the top will change. Continued use of the site after an update constitutes acceptance of the revised terms.</p>\n'
        '</div></div>\n'
    )
    ld = [breadcrumb_jsonld([("Home", ""), ("Terms", "terms.html")], "terms.html")]
    write("terms.html", layout(title, desc, "terms.html", 0, body, jsonld_blocks=ld))


def build_404():
    base_path = "/" + SITE_URL.split("//", 1)[1].split("/", 1)[1]
    body = (
        '<div class="container"><div class="center-box">'
        '<h1>Page not found</h1>'
        '<p class="lead">The page you asked for does not exist on RentRiskAtlas.</p>'
        '<p style="margin-top:16px"><a class="btn primary" href="{base}">Open the county database</a> '
        '<a class="btn" href="{base}states/">Browse all states</a></p>'
        '</div></div>\n'
    ).format(base=base_path)
    page = layout("Page Not Found | RentRiskAtlas", "The page you asked for could not be found on RentRiskAtlas.", "404.html", 0, body)
    write("404.html", page)


# --------------------------------------------------------------------------- data files (search index shards, manifest, full dataset)

def build_data_files():
    os.makedirs(DATA_DIR, exist_ok=True)
    # Full downloadable dataset: meta + states + counties (exact values)
    full = {"meta": META, "states": STATES, "counties": COUNTIES}
    with open(os.path.join(DATA_DIR, "counties-full.json"), "w", encoding="utf-8") as fh:
        json.dump(full, fh, ensure_ascii=False, separators=(",", ":"))

    # Search index: 6 shards grouped by state name order
    n_shards = 6
    ordered_states = [s["abbr"] for s in STATES_BY_NAME]
    buckets = defaultdict(list)
    for i, ab in enumerate(ordered_states):
        buckets[i * n_shards // len(ordered_states)].append(ab)
    shards = []
    for b in range(n_shards):
        states_in = set(buckets[b])
        arr = []
        for c in sorted(COUNTIES, key=lambda x: (x["state_name"], x["name"].lower())):
            if c["state"] not in states_in:
                continue
            arr.append([
                c["fips"], c["name"], c["state"], c["state_name"],
                c["fmr"][0], c["fmr"][1], c["fmr"][2], c["fmr"][3], c["fmr"][4],
                c["yoy"][2], round(c["nri"]["risk_score"], 1),
                ["Very Low", "Relatively Low", "Relatively Moderate", "Relatively High", "Very High"].index(c["nri"]["risk_rating"]),
                round(c["nri"]["eal_total"], 1), c["pop2024"], round(c["rent_pctl_nat"], 1), c["page"],
            ])
        fn = "data/counties-{}.json".format(b)
        with open(os.path.join(ROOT, fn), "w", encoding="utf-8") as fh:
            json.dump(arr, fh, ensure_ascii=False, separators=(",", ":"))
        shards.append(fn)
    manifest = {
        "dataset": "US County Rent & Natural Hazard Risk Database",
        "updated": BUILD_DATE,
        "count": len(COUNTIES),
        "fields": ["fips", "name", "stateAbbr", "stateName", "fmr0", "fmr1", "fmr2", "fmr3", "fmr4",
                   "yoy2Pct", "riskScore", "ratingIdx", "eal", "pop2024", "rentPctl", "href"],
        "ratings": ["Very Low", "Relatively Low", "Relatively Moderate", "Relatively High", "Very High"],
        "shards": shards,
    }
    with open(os.path.join(DATA_DIR, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    print("wrote data files:", len(shards), "shards + manifest + counties-full.json")


# --------------------------------------------------------------------------- sitemap, robots, assets

def build_extras():
    urls = [(SITE_URL, BUILD_DATE, "1.0", "daily")]
    urls.append((SITE_URL + "states/", BUILD_DATE, "0.9", "weekly"))
    urls.append((SITE_URL + "counties/", BUILD_DATE, "0.8", "monthly"))
    for s in STATES_BY_NAME:
        urls.append((SITE_URL + "states/{}.html".format(s["slug"]), BUILD_DATE, "0.8", "monthly"))
    for c in sorted([c for c in COUNTIES if c["featured"]], key=lambda x: x["slug"]):
        urls.append((SITE_URL + "counties/{}.html".format(c["slug"]), BUILD_DATE, "0.6", "monthly"))
    for p in ["methodology.html", "about.html", "privacy.html", "terms.html"]:
        urls.append((SITE_URL + p, BUILD_DATE, "0.4", "yearly"))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, mod, pri, freq in urls:
        xml.append("  <url><loc>{}</loc><lastmod>{}</lastmod><changefreq>{}</changefreq><priority>{}</priority></url>".format(loc, mod, freq, pri))
    xml.append("</urlset>\n")
    write("sitemap.xml", "\n".join(xml))
    write("robots.txt", "User-agent: *\nAllow: /\n\nSitemap: {}sitemap.xml\n".format(SITE_URL))
    write(".nojekyll", "")
    # GitHub Pages custom domain: the CNAME file holds the host of SITE_URL
    host = SITE_URL.split("//", 1)[1].split("/", 1)[0]
    if host.endswith(".github.io"):
        if os.path.exists(os.path.join(ROOT, "CNAME")):
            os.remove(os.path.join(ROOT, "CNAME"))
    else:
        write("CNAME", host + "\n")

    # assets
    os.makedirs(ASSETS_DIR, exist_ok=True)
    for name in ("style.css", "app.js", "favicon.svg", "ga-init.js", "consent.js"):
        src = os.path.join(STATIC_DIR, name)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(ASSETS_DIR, name))
    print("sitemap urls:", len(urls))


def main():
    build_home()
    build_states_index()
    build_counties_index()
    for s in STATES_BY_NAME:
        build_state_page(s)
    feats = [c for c in COUNTIES if c["featured"]]
    for c in feats:
        build_county_page(c)
    build_about()
    build_methodology()
    build_privacy()
    build_terms()
    build_404()
    build_data_files()
    build_extras()
    print("pages: 1 home + 1 states index + {} states + 1 counties index + {} county profiles + 5 static".format(len(STATES), len(feats)))
    if TITLE_ISSUES:
        print("TITLE LENGTH ISSUES:")
        for name, cands in TITLE_ISSUES:
            print("  ", name, [c[0] for c in cands], cands[0][1])
    if DESC_ISSUES:
        print("DESC LENGTH ISSUES:", len(DESC_ISSUES))
        for item in DESC_ISSUES[:10]:
            print("  ", item)
    if TITLE_ISSUES or DESC_ISSUES:
        sys.exit(2)


if __name__ == "__main__":
    main()
