# RentRiskAtlas — US County Rent & Natural Hazard Risk Database

**Live site:** https://rentriskatlas.runlocaltools.com/ (GitHub Pages custom domain — `CNAME` = `rentriskatlas.runlocaltools.com`; Cloudflare DNS `rentriskatlas` CNAME → `2chil.github.io`, DNS only; Enforce HTTPS on. The legacy `https://runlocaltools.com/RentRiskAtlas/` and `https://2chil.github.io/RentRiskAtlas/` URLs 301-redirect here)

A static, searchable database that puts two official U.S. federal datasets side by side for every
county-level jurisdiction in the **50 states and DC (3,144 counties and equivalents)**:

| Dataset | Publisher | Vintage | Used for |
|---|---|---|---|
| Fair Market Rents (FMR), county level — `FY27_FMRs.xlsx` | U.S. Department of Housing and Urban Development (HUD) | **FY2027**, effective October 1, 2026 (91 FR 56156) | 0–4 bedroom gross rents, state/US comparisons, FY2026→FY2027 change (vs `FY26_FMRs_revised.xlsx`, revised May 21, 2026) |
| National Risk Index (NRI), counties — `NRI_Table_Counties.csv` | Federal Emergency Management Agency (FEMA) | **v1.20, December 2025** | Overall risk score/rating/percentile, expected annual loss, social vulnerability, community resilience, 18 hazard scores |

All figures are read directly from the official files and matched by 5-digit county FIPS code
(**3,144 of 3,144 matched, zero missing core values**). No estimates, synthetic data or manual
edits. State and national medians, year-over-year changes and percentiles are arithmetic
aggregates of the county values and are labelled as calculations on the site.

> RentRiskAtlas is an independent publication. It is not affiliated with, endorsed by, or
> sponsored by HUD, FEMA or any government agency. This product uses FEMA's National Risk Index
> dataset but is not endorsed by FEMA. Nothing here is legal, financial, insurance or rental advice.

## Site contents

```
/                          Home: client-side search/filter/sort/compare over all 3,144 counties
/states/                   All 50 states + DC at a glance (table)
/states/{state}.html       51 state hubs: rents by bedroom, top/bottom counties, YoY change,
                           risk ratings, leading hazards, renter checklist, all-county table
/counties/                 150 featured county profiles (index)
/counties/{state}-{county}.html   FMR table, state/US comparison, NRI components, 18 hazards,
                           checklist tied to the county's top hazards, LeaseOrbit/StormOrbit links
/about.html  /methodology.html  /privacy.html  /terms.html  404.html
/robots.txt  /sitemap.xml  /.nojekyll  /CNAME
/assets/                   style.css (light+dark), app.js (county explorer), ga-init.js (GA4 Consent Mode v2),
                           consent.js (cookie banner), favicon.svg, og-image.png
/data/                     manifest.json + 6 search-index shards (counties-0..5.json)
                           counties-full.json (complete downloadable dataset)
```

- **SEO:** every page has a unique 55–65 character `<title>`, 140–160 character meta
  description, canonical URL, Open Graph/Twitter tags and JSON-LD (`WebSite` + `Dataset` on the
  home page, `BreadcrumbList` everywhere else). All internal links are relative — no `index.html`
  hrefs, no root-absolute paths (except the 404 page, which maps to the repo path).
- **Analytics & consent (GA4 Consent Mode v2):** every page loads `assets/ga-init.js` (Google
  Analytics 4 measurement ID `G-MY6WX80BKC`, Consent Mode v2 default `denied` for ad_storage,
  ad_user_data, ad_personalization and analytics_storage) and `assets/consent.js` (bottom consent
  banner with Accept / Decline, the choice kept in `localStorage` key `rentriskatlas_consent`, and
  a footer "Cookie settings" button that reopens the banner). `page_location` is sent as origin +
  path only, so the explorer's `?q=` / filter query string never reaches Google; enhanced
  measurement is turned off in the GA4 stream. Each page declares a Content-Security-Policy that
  allows only `'self'` and `https://www.googletagmanager.com` scripts plus Google Analytics
  connect hosts. Privacy details: `/privacy.html#cookies`.
- **Ads:** `.ad-slot` containers are reserved and empty; no AdSense script is included (not
  approved yet). When AdSense is approved, add the script tag to the page `<head>` (in
  `scripts/build_site.py` `head_html`) and load ad units into the `.ad-slot` divs, and update the
  privacy policy first.
- **Custom domain:** live at `rentriskatlas.runlocaltools.com` (Cloudflare CNAME → `2chil.github.io`,
  DNS only; GitHub Pages custom domain + Enforce HTTPS). `RRATLAS_SITE_URL` defaults to
  `https://rentriskatlas.runlocaltools.com/`; `scripts/build_site.py` writes the `CNAME` file from
  that host, so canonical/OG/sitemap/JSON-LD and the 404 link all follow the domain. The root
  `runlocaltools.com` hub and sibling sites are not touched by this repository.

## Rebuild from source (one command)

```bash
bash build.sh                 # download official files → build data → build pages → verify
bash build.sh --skip-fetch    # reuse data/raw/ already downloaded
```

What it runs:

| Step | Script | What it does |
|---|---|---|
| 1 | `scripts/fetch_data.py` | Downloads HUD `FY27_FMRs.xlsx`, `FY26_FMRs_revised.xlsx`, FY2027 reevaluation list and methodology PDF, and FEMA `NRI_Table_Counties.zip` into `data/raw/` (git-ignored). fema.gov's CDN blocks plain clients, so the NRI zip is fetched through headless Chromium (Playwright). |
| 2 | `scripts/build_data.py` | Aggregates HUD's county and New England town rows to 3,144 county-equivalents, joins to FEMA NRI by FIPS, computes state/national aggregates and ranks, selects the 150 featured counties, writes `build/dataset.json`. |
| 3 | `scripts/build_og.py` | Renders `assets/og-image.png` (1200×630) with Pillow. |
| 4 | `scripts/build_site.py` | Generates all 209 HTML pages, search-index shards, `sitemap.xml`, `robots.txt`, `CNAME`, copies assets. |
| 5 | `scripts/verify_output.py` | Re-reads the raw files independently and checks every county value, core fields, titles/descriptions, canonical uniqueness, JSON-LD, links and anchors, sitemap, shards, etc. (59 checks). |
| 6 | `scripts/smoke_test.py` | Playwright desktop + mobile test of the explorer and representative pages (72 checks). Run with the env vars noted at the top of the file. |

Environment overrides: `RRATLAS_BUILD_DATE` (default `2026-12-25`), `RRATLAS_SITE_URL`
(default `https://rentriskatlas.runlocaltools.com/`).

Dependencies: Python 3.12, `openpyxl`, `Pillow`, `playwright` (only for the FEMA download fallback
and the smoke test). See `requirements.txt`.

## Data rules worth knowing (full detail on /methodology.html)

- **HUD file rows:** 4,764 → exclude 84 territory rows (PR, VI, AS, GU, MP) and one non-county
  artifact row ("Sullivan part", FIPS 29056, "Sullivan city part of Crawford County") → 4,679
  rows → 3,144 county-equivalents (Connecticut's nine planning regions included).
- **Multi-area New England counties (15):** HUD publishes town-level rows in CT, ME, MA, NH, RI and
  VT. Where a county's towns fall in several HUD FMR areas, the headline value is the area with
  the largest share of the county's HUD `pop2024`; all sub-area values are listed on the county
  page. No averaging.
- **HUD reevaluation list:** HUD's *Reevaluation Requests for FY 2027 Fair Market Rents* lists 12
  FMR areas (+2 ZIPs in Grafton County, NH) where FY2026 FMRs remain in effect as of Oct 1, 2026;
  19 counties are flagged on the site with a callout/badge.
- **NRI:** ratings *Not Applicable* / *Insufficient Data* are shown as not rated, never as zero.
  The file has 3,232 county rows across 56 states/territories; 3,144 are in the 50 states + DC.
- **State/national medians are simple (unweighted) statistics across county headline FMRs**, not
  population-weighted and not official HUD state figures. EAL per resident is EAL ÷ NRI population.

## Repository layout

```
scripts/                  build pipeline (see table above) + static/ (style.css, app.js, favicon.svg, ga-init.js, consent.js)
data/                     published JSON (search shards, manifest, counties-full.json); data/raw/ is git-ignored
assets/                   built CSS/JS/favicon/OG image (incl. ga-init.js, consent.js)
states/  counties/        generated HTML
index.html  about.html  methodology.html  privacy.html  terms.html  404.html
CNAME  .nojekyll  robots.txt  sitemap.xml
```

## Verification summary (2026-12-25 build)

- `scripts/verify_output.py`: **59 / 59 checks passed** — 3,144/3,144 FMR (FY2027 & FY2026) and NRI
  values match the raw files; 0 missing core values; all internal links and anchors resolve;
  209 HTML pages; all titles 55–65 chars and descriptions 140–160 chars; 208 sitemap URLs.
- `scripts/smoke_test.py`: **72 / 72 checks passed** (desktop 1280×900 + mobile 390×844), including GA4
  Consent Mode v2 (default denied, Accept/Decline/update, path-only `page_location` on `?q=` deep
  link), CSP meta, cookie banner, zero console errors and zero page-level horizontal overflow on mobile.
- `scripts/verify_live.py` (deployed site): **77 / 77 checks passed** — 19 representative pages
  byte-match the local build at https://rentriskatlas.runlocaltools.com/, assets/data/sitemap/CNAME
  served, legacy `runlocaltools.com/RentRiskAtlas/` and `2chil.github.io/RentRiskAtlas/`
  301-redirect to the live host, HTTP → HTTPS, GA4 tag loader `G-MY6WX80BKC` requested, Consent
  Mode v2 default denied with path-only `page_location`, consent banner/Cookie settings and
  Accept → `analytics_storage: granted`, live explorer loads 3,144 counties and search works
  with zero console errors. Screenshot: `/workspace/browser/rentriskatlas-subdomain-live.png`.
- Spot checks: Los Angeles County, CA (06037) FY2027 2BR FMR **$2,964**, NRI risk score **100.0
  Very High**, EAL **$7,601,846,373**; Cook County, IL (17031) $2,011 / 100.0 / $2,424,304,449;
  Harris County, TX (48201) $1,497 / 99.9 / $2,217,702,383.

## Citation

RentRiskAtlas (2026). *US County Rent & Natural Hazard Risk Database* [FY2027 HUD Fair Market
Rents; FEMA National Risk Index v1.20, December 2025]. https://rentriskatlas.runlocaltools.com/

- U.S. Department of Housing and Urban Development, *FY 2027 Fair Market Rents, County Level Data*
  (`FY27_FMRs.xlsx`), effective October 1, 2026, https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27_FMRs.xlsx
- Federal Emergency Management Agency, *National Risk Index* v1.20 (December 2025),
  `NRI_Table_Counties.csv`, https://www.fema.gov/about/reports-and-data/openfema/nri/v120/NRI_Table_Counties.zip
