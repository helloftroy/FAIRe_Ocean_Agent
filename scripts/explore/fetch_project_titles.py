#!/usr/bin/env python3
"""ENA study titles for the projects of foreign samples that no exported
study holds (2026-12-12, explore.md A2j). Public ENA portal only.
Usage: python scripts/explore/fetch_project_titles.py SAMPLE_AUDIT_CSV OUT_CSV"""
import csv, json, re, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
csv.field_size_limit(10**9)
BP = re.compile(r"^PRJ(NA|EB|DB)\d+$")
ENA = "https://www.ebi.ac.uk/ena/portal/api/search"

def fetch(accs):
    q = " OR ".join(f'study_accession="{a}"' for a in accs)
    data = urllib.parse.urlencode({"result": "study", "query": q, "fields": "study_accession,study_title,study_description",
                                   "format": "json", "limit": 0}).encode()
    for i in range(5):
        try:
            req = urllib.request.Request(ENA, data=data, headers={"User-Agent": "faire-sample-audit"})
            with urllib.request.urlopen(req, timeout=300) as r:
                body = r.read()
            return json.loads(body) if body.strip() else []
        except Exception as exc:  # noqa: BLE001
            if i == 4:
                print("failed", len(accs), exc, file=sys.stderr)
                return []
            time.sleep(10 * (i + 1))

def main():
    audit, out = sys.argv[1], sys.argv[2]
    projs = set()
    for r in csv.DictReader(open(audit, newline="")):
        if r["status"] == "foreign":
            projs.update(p for p in r["true_projects"].split() if BP.match(p))
    projs = sorted(projs)
    chunks = [projs[i:i + 100] for i in range(0, len(projs), 100)]
    rows = {}
    with ThreadPoolExecutor(4) as pool:
        for res in pool.map(fetch, chunks):
            for x in res:
                rows[x["study_accession"]] = (x.get("study_title") or "", (x.get("study_description") or "")[:500])
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["project", "title", "description"])
        for p in projs:
            t, d = rows.get(p, ("", ""))
            w.writerow([p, t, d])
    print(f"{len(projs):,} projects, {sum(1 for p in projs if rows.get(p, ('',))[0]):,} with a title")

main()
