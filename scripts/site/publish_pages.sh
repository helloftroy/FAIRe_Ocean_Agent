#!/bin/bash
# Publish the website to the gh-pages branch of this repo (2026-12-04).
# The site then lives at https://<user>.github.io/<repo>/ once GitHub
# Pages is set to "Deploy from a branch: gh-pages / (root)" in the repo
# settings (one time).
#
#   python scripts/site/build_site_data.py STRICT_DIR site/data --titles TITLES_CSV
#   python scripts/site/build_pages.py
#   bash scripts/site/publish_pages.sh
#
# gh-pages holds only the built site (one commit per publish, history
# replaced each time so old data files do not pile up).
set -euo pipefail
GIT=/usr/bin/git
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DIST="${ROOT}/site_dist"
[ -f "${DIST}/index.html" ] || { echo "No ${DIST}/index.html: run scripts/site/build_pages.py first." >&2; exit 2; }
TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT
cp -R "${DIST}/." "${TMP}/"
cd "${TMP}"
${GIT} init -q -b gh-pages
${GIT} add -A
${GIT} -c user.name="$(${GIT} -C "${ROOT}" config user.name)" -c user.email="$(${GIT} -C "${ROOT}" config user.email)" \
  commit -q -m "Website build $(date +%Y-%m-%d)"
${GIT} push -q -f "$(${GIT} -C "${ROOT}" remote get-url origin)" gh-pages
echo "Pushed site to gh-pages."
