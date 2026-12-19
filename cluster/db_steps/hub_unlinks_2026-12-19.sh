#!/bin/bash
# Unlink other studies' samples from 18 hand-reviewed hub studies
# (2026-12-19, explore.md A2t; curation/hub_unlinks_2026-12-19.csv,
# 23,030 links, each hub with its reason). Mostly JGI GOLD records whose
# study name, accession and samples disagree, plus methods/database papers
# (EBI Metagenomics 2017, mOTUs, metaPR2) holding Tara Oceans and other
# studies' samples. A link goes only when the sample stays with another kept
# study (re-homed there if the hub was its home); links the hub's paper text
# cites stay. Runs after drop_nonmarine_studies_2026-12-19.sh (name order).
#   git pull
#   cp cluster/db_steps/hub_unlinks_2026-12-19.sh data/db_steps/pending/
set -euo pipefail
OUT=data/audits/hub_unlinks_2026-12-19
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
python scripts/unlink_hub_samples.py --db "${DB_FILE}" --links curation/hub_unlinks_2026-12-19.csv --out "${OUT}" --apply --run-label hub-unlinks-2026-12-19
echo "hub unlinks done: $(date)"
