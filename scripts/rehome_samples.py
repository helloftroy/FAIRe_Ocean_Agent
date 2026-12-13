#!/usr/bin/env python3
"""Move samples filed under the wrong study to the study that owns their
BioProject (explore.md A2j, 2026-12-12).

Input: sample_audit.csv from scripts/explore/sample_project_audit.py. A
"foreign" sample is one whose real project (ENA run / sample record) is
not a project of the study it is filed under. They came from the
SAMEA/SAMD-as-UID bug chain (data_integrity_audit.md Finding 1) under JGI
GOLD studies, which the November curation exempted, and from reanalysis
papers whose cited datasets were filed under the reanalysis study.

For each foreign sample (and its child runs), with W = the study it is
filed under now:
- target T = a non-merged study holding one of the sample's real projects
  as a bioproject / ENA study / SRA study identifier from a source that is
  not the bug chain (not external_identifier_sequence_accession_resolution,
  not a biosample fetch);
- no such study: the project goes to OUT/seeds_missing_projects.csv (title
  from --titles when given), W gives up the project identifier, and the
  samples move on a second run, after `ingest-seeds` has created the
  project's own study (samples already in a study holding their project
  are skipped, so a rerun is safe);
- move: entities.study_id W -> T (root too), entity_studies home row to T,
  raw_facts (entity, W) -> (entity, T), drop the (entity, W) standardized
  values (re-mapping T rebuilds them);
- W keeps a shares_accession_with link only when W's own paper cites the
  project (an identifier from a paper text / PDF scan), i.e. a real
  reanalysis; otherwise W loses the sample;
- W loses the chain identifiers: the sample's BioSample accession and the
  project accessions it got through resolution or a biosample fetch, so
  discovery cannot snowball again;
- every move is written to curation_exclusions (action 'rehomed');
- --drop-projects CSV (column project): projects with no study whose ENA
  title is clearly not marine/freshwater are not seeded; their samples
  (and child runs) are deleted, or only unlinked from W when another study
  also links them (apply_curation.py SQL; action 'deleted' / 'unlinked',
  rule rehome_non_marine_project, so later discovery skips them).

Values the pipeline copied onto these samples from W's paper (41 sample
fields can come from study-level facts) disappear with W's values: they
are rebuilt from T's own facts when T is re-mapped.

Writes OUT/: moves.csv, missing_projects.csv, seeds_missing_projects.csv,
affected_studies.txt (for scripts/remap_all.py --studies), emptied_studies.csv
(W left with no samples). Dry run unless --apply.

Usage:
  python scripts/rehome_samples.py --db DB --audit sample_audit.csv --out DIR [--titles project_titles.csv] [--apply]
"""
from __future__ import annotations

import argparse
import collections
import csv
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

csv.field_size_limit(10**9)
PROJECT_TYPES = ("bioproject_accession", "ena_study_accession", "sra_study_accession")
CHAIN_SOURCES = ("external_identifier_sequence_accession_resolution", "ncbi_biosample")
PAPER_SOURCE = re.compile(r"identifier_scan|fulltext|pdf|supplement|text", re.I)
PRJ = re.compile(r"^PRJ(?:NA|EB|DB)\d+$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(sep=" ")


def chunks(xs, n=500):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def make_plan(conn, audit_rows, drop_projects=frozenset()):
    foreign = [r for r in audit_rows if r["status"] == "foreign"]
    acc_projects = {r["samp_name"]: r["true_projects"].split() for r in foreign}
    # exported studies whose own project list (export project_id) holds the sample's project
    audit_owners = {r["samp_name"]: set(r.get("true_project_studies", "").split()) for r in foreign}

    # sample entities
    ent = {}
    for ch in chunks(acc_projects):
        q = ",".join("?" * len(ch))
        for eid, sid, acc in conn.execute(
                f"select entity_id, study_id, external_identifier from entities "
                f"where entity_level='sample' and external_identifier in ({q})", ch):
            ent[acc] = (eid, sid)

    # who holds each project, and how
    all_prj = sorted({p for ps in acc_projects.values() for p in ps})
    holders = collections.defaultdict(list)  # project -> [(study, source, created, relevance)]
    for ch in chunks(all_prj):
        q = ",".join("?" * len(ch))
        for val, sid, src, created, rel, canon, primary in conn.execute(
                f"select ei.identifier_value, ei.study_id, coalesce(ei.source,''), s.created_at, "
                f"s.marine_relevance_status, s.canonical_status, ei.is_primary from external_identifiers ei "
                f"join studies s on s.study_id = ei.study_id "
                f"where ei.identifier_type in ({','.join('?' * len(PROJECT_TYPES))}) and ei.identifier_value in ({q})",
                (*PROJECT_TYPES, *ch)):
            if canon != "merged":
                holders[val].append((sid, src, created or "", rel, bool(primary)))

    moves, missing, drops = [], {}, []
    for acc, projects in acc_projects.items():
        if acc not in ent:
            continue
        eid, w = ent[acc]
        # already where it belongs (a second run, after the seeds were ingested)
        if w in audit_owners[acc] or any(sid == w and prim for p in projects for sid, _s, _c, _r, prim in holders.get(p, [])):
            continue
        owners = []
        for p in projects:
            for sid, src, created, rel, prim in holders.get(p, []):
                # owner: the project is the study's primary identifier (seeds set
                # it) or in its exported project list. Not an owner: a paper that
                # cites it (reuse) or a study that got it through the chain.
                if sid != w and (prim or sid in audit_owners[acc]) and not PAPER_SOURCE.search(src):
                    owners.append((rel == "not_relevant", not prim, created, sid, p))
        # does W's own paper cite one of the projects?
        w_cites = any(sid == w and PAPER_SOURCE.search(src)
                      for p in projects for sid, src, _c, _r, _p in holders.get(p, []))
        if owners:
            owners.sort()
            _nr, _np, _c, t, p = owners[0]
            moves.append({"accession": acc, "entity_id": eid, "from_study": w, "to_study": t, "project": p,
                          "keep_link": int(w_cites)})
        else:
            p = next((x for x in projects if PRJ.match(x)), projects[0] if projects else "")
            if p in drop_projects:
                drops.append({"accession": acc, "entity_id": eid, "from_study": w, "project": p})
            elif p:
                m = missing.setdefault(p, {"project": p, "samples": 0, "from_studies": set()})
                m["samples"] += 1
                m["from_studies"].add(w)
    return moves, missing, drops, acc_projects, holders, set(ent)


def children(conn, eids):
    """Run entities under the moved samples (two levels: experiment run and anything under it)."""
    out, frontier = [], list(eids)
    for _ in range(2):
        nxt = []
        for ch in chunks(frontier):
            q = ",".join("?" * len(ch))
            nxt += [r[0] for r in conn.execute(f"select entity_id from entities where parent_entity_id in ({q})", ch)]
        out += nxt
        frontier = nxt
    return out


def apply_moves(conn, moves, acc_projects, holders, missing, run_label):
    ts = now()
    by_pair = collections.defaultdict(list)
    for m in moves:
        by_pair[(m["from_study"], m["to_study"], m["keep_link"])].append(m)
    t0 = time.time()
    done = 0
    for (w, t, keep), ms in by_pair.items():
        samples = [m["entity_id"] for m in ms]
        ids = samples + children(conn, samples)
        for ch in chunks(ids):
            q = ",".join("?" * len(ch))
            conn.execute(f"update entities set root_study_id = ? where entity_id in ({q}) and root_study_id = ?", (t, *ch, w))
            conn.execute(f"update entities set study_id = ? where entity_id in ({q}) and study_id = ?", (t, *ch, w))
            conn.execute(f"update raw_facts set study_id = ? where entity_id in ({q}) and study_id = ?", (t, *ch, w))
            conn.execute(
                f"delete from standardized_value_evidence where standardized_value_id in (select standardized_value_id "
                f"from standardized_values where study_id = ? and entity_id in ({q}))", (w, *ch))
            conn.execute(f"delete from standardized_values where study_id = ? and entity_id in ({q})", (w, *ch))
            # links: T becomes home; W keeps a shared link only for a real reanalysis
            conn.execute(f"delete from entity_studies where study_id = ? and entity_id in ({q})", (w, *ch))
            have_t = {r[0] for r in conn.execute(
                f"select entity_id from entity_studies where study_id = ? and entity_id in ({q})", (t, *ch))}
            conn.execute(f"update entity_studies set relationship_type='is_home_of' where study_id = ? and entity_id in ({q})", (t, *ch))
            conn.executemany(
                "insert into entity_studies (entity_study_id, entity_id, study_id, relationship_type, confidence, created_at, updated_at) "
                "values (?,?,?,?,?,?,?)",
                [(f"ENTST-{uuid4().hex[:12]}", e, t, "is_home_of", "structured_source", ts, ts) for e in ch if e not in have_t])
            if keep:
                conn.executemany(
                    "insert into entity_studies (entity_study_id, entity_id, study_id, relationship_type, confidence, created_at, updated_at) "
                    "values (?,?,?,?,?,?,?)",
                    [(f"ENTST-{uuid4().hex[:12]}", e, w, "shares_accession_with", "structured_source", ts, ts) for e in ch])
        # W loses the chain identifiers
        accs = [m["accession"] for m in ms]
        for ch in chunks(accs):
            q = ",".join("?" * len(ch))
            conn.execute(f"delete from external_identifiers where study_id = ? and identifier_value in ({q})", (w, *ch))
        prjs = sorted({p for m in ms for p in acc_projects[m["accession"]]})
        if not keep:
            for ch in chunks(prjs):
                q = ",".join("?" * len(ch))
                conn.execute(
                    f"delete from external_identifiers where study_id = ? and identifier_value in ({q}) "
                    f"and coalesce(source,'') in ({','.join('?' * len(CHAIN_SOURCES))})", (w, *ch, *CHAIN_SOURCES))
        conn.executemany(
            "insert into curation_exclusions (curation_id, level, accession, entity_id, study_id, action, rule, reason, run_label, created_at) "
            "values (?,?,?,?,?,?,?,?,?,?)",
            [(f"CURAT-{uuid4().hex[:12]}", "sample", m["accession"], m["entity_id"], w, "rehomed",
              "rehome_foreign_sample", f"to {t} ({m['project']}){'; reanalysis link kept' if keep else ''}", run_label, ts)
             for m in ms])
        done += len(ms)
        if done % 1000 < len(ms):
            conn.commit()
            print(f"  moved {done:,} samples ({time.time() - t0:.0f}s)", flush=True)
    # projects with no owning study: W gives up the project identifier, whatever
    # its source, or ingest-seeds would match the seed to W instead of
    # creating the project's own study (a paper-cited project too: that
    # reuse then shows only in missing_projects.csv, not as a shared link)
    for p, info in missing.items():
        for w in info["from_studies"]:
            conn.execute("delete from external_identifiers where study_id = ? and identifier_value = ?", (w, p))
    conn.commit()


def apply_drops(conn, drops, run_label):
    """Samples of clearly non-marine projects that no study owns: delete them
    (with their runs), or unlink them from W when another study links them."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from apply_curation import _ENTITY_DELETES, _UNLINK_DELETES, _record  # noqa: E402

    conn.execute("create temp table if not exists cur_x (entity_id text primary key, accession text)")
    conn.execute("create temp table if not exists cur_u (entity_id text, study_id text, accession text, primary key (entity_id, study_id))")
    by_eid = {d["entity_id"]: d for d in drops}
    others = set()
    for ch in chunks(by_eid):
        q = ",".join("?" * len(ch))
        for eid, sid in conn.execute(f"select entity_id, study_id from entity_studies where entity_id in ({q})", ch):
            if sid != by_eid[eid]["from_study"]:
                others.add(eid)
    unlink = [d for d in drops if d["entity_id"] in others]
    delete = [d for d in drops if d["entity_id"] not in others]
    rule = "rehome_non_marine_project"
    for ch in chunks(unlink, 5000):
        kids = children(conn, [d["entity_id"] for d in ch])
        conn.execute("delete from cur_u")
        conn.executemany("insert or ignore into cur_u values (?,?,?)",
                         [(d["entity_id"], d["from_study"], d["accession"]) for d in ch]
                         + [(k, w, "") for k in kids for w in {d["from_study"] for d in ch}])
        for sql in _UNLINK_DELETES:
            conn.execute(sql)
        _record(conn, [("sample", d["accession"], d["entity_id"], d["from_study"], "unlinked", rule,
                        f"real project {d['project']} has a non-marine title") for d in ch], run_label)
        conn.commit()
    for ch in chunks(delete, 5000):
        kids = children(conn, [d["entity_id"] for d in ch])
        kid_acc = {}
        for kc in chunks(kids):
            q = ",".join("?" * len(kc))
            kid_acc.update(conn.execute(f"select entity_id, coalesce(external_identifier,'') from entities where entity_id in ({q})", kc))
        conn.execute("delete from cur_x")
        conn.executemany("insert or ignore into cur_x values (?,?)",
                         [(d["entity_id"], d["accession"]) for d in ch] + [(k, kid_acc.get(k, "")) for k in kids])
        for sql in _ENTITY_DELETES:
            conn.execute(sql)
        _record(conn, [("sample", d["accession"], d["entity_id"], d["from_study"], "deleted", rule,
                        f"real project {d['project']} has a non-marine title") for d in ch], run_label)
        conn.commit()
    for w, p in {(d["from_study"], d["project"]) for d in drops}:
        conn.execute("delete from external_identifiers where study_id = ? and identifier_value = ?", (w, p))
    conn.commit()
    print(f"non-marine projects: {len(delete):,} samples deleted, {len(unlink):,} unlinked from the wrong study", flush=True)


def cleanup(conn, supported_csv: str, out: Path, run_label: str) -> None:
    """Run once, before pass 1 (2026-12-12, explore.md A2k).

    1. Stray project identifiers: a project identifier added by the bug
       chain (CHAIN_SOURCES, not primary) stays only where the study's own
       samples belong to that project (supported_csv: study_id, project
       from the audit's "own" samples; exported_study rows list every
       exported study). Discovery fetches every project a study holds,
       whatever the source, so a stray one pulls the wrong samples back in.
    2. Seed records of an earlier rehome/recover ingest that joined a study
       not holding the seed's project as primary (ingest-seeds matched any
       holder): the seed fact goes; the project is seeded again with
       --primary-only.
    """
    supported, exported = set(), set()
    for r in csv.DictReader(open(supported_csv, newline="")):
        exported.add(r["study_id"])
        if r["project"]:
            supported.add((r["study_id"], r["project"]))
    q_types = ",".join("?" * len(PROJECT_TYPES))
    q_src = ",".join("?" * len(CHAIN_SOURCES))
    rows = conn.execute(
        f"select identifier_id, study_id, identifier_type, identifier_value, source from external_identifiers "
        f"where identifier_type in ({q_types}) and source in ({q_src}) and coalesce(is_primary, 0) = 0",
        (*PROJECT_TYPES, *CHAIN_SOURCES)).fetchall()
    stray = [r for r in rows if r[1] not in exported or (r[1], r[3]) not in supported]
    with (out / "stray_identifiers.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["identifier_id", "study_id", "identifier_type", "identifier_value", "source", "study_exported"])
        w.writerows([(*r, int(r[1] in exported)) for r in stray])
    for ch in chunks([r[0] for r in stray]):
        conn.execute(f"delete from external_identifiers where identifier_id in ({','.join('?' * len(ch))})", ch)
    conn.commit()
    print(f"stray project identifiers: {len(stray):,} of {len(rows):,} chain-sourced removed "
          f"({sum(1 for r in stray if r[1] in exported):,} in exported studies) -- stray_identifiers.csv", flush=True)

    import json
    facts = conn.execute(
        "select fact_id, study_id, raw_value from raw_facts where fact_type_candidate = 'seed_record' "
        "and source_locator = 'seed_file' and (raw_value like '%\"seed_id\":\"rehome-%' "
        "or raw_value like '%\"seed_id\":\"recover-%')").fetchall()
    wrong = []
    for fid, sid, raw in facts:
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        p = d.get("bioproject_accession") or d.get("ena_study_accession") or d.get("sra_study_accession")
        if p and not conn.execute(
                "select 1 from external_identifiers where study_id = ? and identifier_value = ? and is_primary = 1",
                (sid, p)).fetchone():
            wrong.append((fid, sid, d.get("seed_id", ""), p))
    with (out / "misjoined_seeds.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["fact_id", "study_id", "seed_id", "project"])
        w.writerows(wrong)
    for ch in chunks([x[0] for x in wrong]):
        conn.execute(f"delete from raw_facts where fact_id in ({','.join('?' * len(ch))})", ch)
    conn.commit()
    print(f"seed records joined to a study without the project as primary: {len(wrong):,} of {len(facts):,} removed "
          f"-- misjoined_seeds.csv", flush=True)


def write_not_found(conn, audit_rows, found: set[str], out: Path) -> None:
    """Foreign samples with no sample entity: what the database has under that accession."""
    lost = [r["samp_name"] for r in audit_rows if r["status"] == "foreign" and r["samp_name"] not in found]
    info = collections.defaultdict(list)
    for ch in chunks(lost):
        q = ",".join("?" * len(ch))
        for acc, lvl, sid in conn.execute(
                f"select external_identifier, entity_level, study_id from entities where external_identifier in ({q})", ch):
            info[acc].append(f"entity:{lvl}:{sid}")
        for acc, action, rule, label in conn.execute(
                f"select accession, action, rule, run_label from curation_exclusions where accession in ({q})", ch):
            info[acc].append(f"curation:{action}:{rule}:{label}")
    with (out / "not_found.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["accession", "what_the_db_has"])
        w.writerows((a, " ".join(info.get(a, []))) for a in lost)
    kinds = collections.Counter((info[a][0].split(":")[0] + ":" + info[a][0].split(":")[1]) if info.get(a) else "nothing"
                                for a in lost)
    print(f"foreign samples not found as sample entities: {len(lost):,} {dict(kinds.most_common(6))} -- not_found.csv",
          flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--audit", required=True, help="sample_audit.csv")
    ap.add_argument("--out", required=True)
    ap.add_argument("--titles", help="CSV project,title (ENA study titles) for the seeds of missing projects")
    ap.add_argument("--drop-projects", help="CSV with a project column: no-owner projects with a non-marine title; "
                    "their samples are deleted instead of seeded")
    ap.add_argument("--cleanup", help="CSV study_id,project (projects supported by the study's own samples): "
                    "remove stray chain-sourced project identifiers and misjoined seed records first (needs --apply)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--flag-emptied", action="store_true",
                    help="mark a study left with no samples and a non-marine title (marine_audit.categorize) not_relevant")
    ap.add_argument("--run-label", default=f"rehome-{datetime.now():%Y-%m-%d}")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(f"file:{a.db}" + ("" if a.apply else "?mode=ro"), uri=True, timeout=600)
    if a.apply and not conn.execute("select 1 from sqlite_master where name='curation_exclusions'").fetchone():
        sys.exit("curation_exclusions table missing: run `alembic upgrade head` first")
    if a.apply:
        # children() looks runs up by parent; without this index every lookup
        # scans the whole entities table (2026-12-12: pass 1 ran for hours)
        t = time.time()
        conn.execute("create index if not exists ix_entities_parent_entity_id on entities (parent_entity_id)")
        conn.commit()
        print(f"index on entities.parent_entity_id ready ({time.time() - t:.0f}s)", flush=True)

    rows = list(csv.DictReader(open(a.audit, newline="")))
    t0 = time.time()
    if a.cleanup and a.apply:
        cleanup(conn, a.cleanup, out, a.run_label)
    drop = {r["project"] for r in csv.DictReader(open(a.drop_projects, newline=""))} if a.drop_projects else set()
    moves, missing, drops, acc_projects, holders, found = make_plan(conn, rows, drop)
    write_not_found(conn, rows, found, out)
    titles = {r["project"]: r["title"] for r in csv.DictReader(open(a.titles, newline=""))} if a.titles else {}

    with (out / "moves.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["accession", "entity_id", "from_study", "to_study", "project", "keep_link"])
        w.writeheader()
        w.writerows(moves)
    with (out / "drops.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["accession", "entity_id", "from_study", "project"])
        w.writeheader()
        w.writerows(drops)
    with (out / "missing_projects.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["project", "samples", "from_studies", "title"])
        for p, m in sorted(missing.items(), key=lambda kv: -kv[1]["samples"]):
            w.writerow([p, m["samples"], " ".join(sorted(m["from_studies"])), titles.get(p, "")])
    with (out / "seeds_missing_projects.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["seed_id", "title", "doi", "pmid", "pmcid", "bioproject_accession", "ena_study_accession",
                    "sra_study_accession", "dataset_id", "repository", "url", "notes"])
        for p in sorted(missing):
            bp = p if p.startswith("PRJ") else ""
            ena = p if p.startswith("ERP") else ""
            sra = p if p[:3] in ("SRP", "DRP") else ""
            w.writerow([f"rehome-{p}", titles.get(p, ""), "", "", "", bp, ena, sra, "", "ena", "",
                        f"seed_source=rehome; reason=samples filed under another study ({a.run_label})"])
    affected = sorted({m["from_study"] for m in moves} | {m["to_study"] for m in moves}
                      | {w for m in missing.values() for w in m["from_studies"]} | {d["from_study"] for d in drops})
    (out / "affected_studies.txt").write_text("\n".join(affected) + "\n")

    n_keep = sum(m["keep_link"] for m in moves)
    print(f"foreign samples in audit: {sum(1 for r in rows if r['status'] == 'foreign'):,}; "
          f"found in db: {len(moves) + sum(m['samples'] for m in missing.values()):,}")
    print(f"move to an existing study: {len(moves):,} samples "
          f"({len({m['to_study'] for m in moves}):,} target studies; {n_keep:,} keep a reanalysis link)")
    print(f"project has no study yet: {sum(m['samples'] for m in missing.values()):,} samples in {len(missing):,} projects "
          f"-> seeds_missing_projects.csv")
    print(f"non-marine project, removed: {len(drops):,} samples in {len({d['project'] for d in drops}):,} projects -> drops.csv")
    print(f"studies to re-map: {len(affected):,}; plan in {out} ({time.time() - t0:.0f}s)")

    if a.apply:
        apply_moves(conn, moves, acc_projects, holders, missing, a.run_label)
        if drops:
            apply_drops(conn, drops, a.run_label)
        left = []
        candidates = ({m["from_study"] for m in moves} | {d["from_study"] for d in drops}
                      | {r["home_study"] for r in rows if r["status"] == "foreign"})
        for w in sorted(candidates):
            n = conn.execute("select count(*) from entities where study_id=? and entity_level='sample'", (w,)).fetchone()[0]
            if n == 0:
                title = conn.execute("select title from studies where study_id=?", (w,)).fetchone()
                left.append((w, (title[0] if title else "") or ""))
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from marine_audit import categorize  # noqa: E402

        flagged = []
        rows_out = []
        for sid, title in left:
            cat = categorize(title) or ""
            flag = a.flag_emptied and cat in ("medical", "terrestrial", "engineered", "other_host")
            rows_out.append((sid, title, cat, int(flag)))
            if flag:
                flagged.append(sid)
                conn.execute("update studies set marine_relevance_status='not_relevant' where study_id=?", (sid,))
                conn.execute(
                    "insert into curation_exclusions (curation_id, level, accession, entity_id, study_id, action, rule, reason, run_label, created_at) "
                    "values (?,?,?,?,?,?,?,?,?,?)",
                    (f"CURAT-{uuid4().hex[:12]}", "study", None, None, sid, "excluded", "rehome_emptied_non_marine_title",
                     f"no samples left after rehoming; title: {cat}", a.run_label, now()))
        conn.commit()
        with (out / "emptied_studies.csv").open("w", newline="") as fh:
            wr = csv.writer(fh)
            wr.writerow(["study_id", "title", "title_class", "flagged_not_relevant"])
            wr.writerows(rows_out)
        print(f"applied. {len(left):,} studies have no samples left; {len(flagged):,} flagged not_relevant "
              f"(non-marine title) -- emptied_studies.csv")


if __name__ == "__main__":
    main()
