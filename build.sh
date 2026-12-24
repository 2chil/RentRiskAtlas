#!/usr/bin/env bash
# RentRiskAtlas — one-command rebuild from the official federal files.
#   bash build.sh               fetch → data → og image → pages → verify
#   bash build.sh --skip-fetch  reuse data/raw/ already downloaded
#   bash build.sh --with-smoke  also run the local Playwright smoke test
set -euo pipefail
cd "$(dirname "$0")"

SKIP_FETCH=0
WITH_SMOKE=0
for arg in "$@"; do
  case "$arg" in
    --skip-fetch) SKIP_FETCH=1 ;;
    --with-smoke) WITH_SMOKE=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

if [ "$SKIP_FETCH" -eq 0 ]; then
  echo "== 1/5 fetch official source files =="
  python3 scripts/fetch_data.py
fi
echo "== 2/5 build dataset =="
python3 scripts/build_data.py
echo "== 3/5 OG image =="
python3 scripts/build_og.py
echo "== 4/5 build pages =="
python3 scripts/build_site.py
echo "== 5/5 verify output =="
python3 scripts/verify_output.py

if [ "$WITH_SMOKE" -eq 1 ]; then
  echo "== smoke test =="
  LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu}" \
  FONTCONFIG_FILE="${FONTCONFIG_FILE:-/workspace/work/ocr-tool/tests_dev/fonts.conf}" \
  python3 scripts/smoke_test.py
fi
echo "done."
