#!/usr/bin/env python3
"""Point every sample at the study that owns its project, over all of its
links (2026-12-14, explore.md A2l). Follows scripts/rehome_samples.py,
which looked only at a sample's home study (entities.study_id), left the
other entity_studies links in place, and lost track of legacy sequencing
runs (no parent_entity_id): MAP_FAIRE then rebuilt 24,021 deleted samples
from those runs.

Per sample entity (accession A, real projects P from ENA, current links L):
  blocked   studies curation took A out of (curation_exclusions: deleted,
            unlinked, or rehomed without a kept reanalysis link)
  owners    studies holding a project of P as is_primary, not from a paper
            text scan, not blocked, not in --not-owners; best first:
            not 'not_relevant', then oldest
  citers    studies whose paper text names a project of P (identifier
            source matches PAPER_SOURCE), not blocked, plus studies a
            rehome kept a reanalysis link for
  1. A is in --audit (foreign in the export) or its home is blocked, and
     there is an owner: home becomes the best owner; the old home stays
     only as a citer; every link that is neither owner nor citer goes.
  2. Otherwise only links to blocked studies, and links that are neither
     the home, an owner nor a citer, go. The home is never changed here,
     so a paper whose own data was found in its text keeps its samples.
  3. No owner and P's project is in --drop-projects (non-marine): links
     that are not citers go; with no link left the sample is deleted.
  4. No owner otherwise: the project is listed for a seed
     (seeds_missing_projects.csv); a second run after ingest moves it.
  5. P unknown (no ENA record): blocked links go; a sample left with no
     link is deleted (curation had removed it from every study it is in).
Runs go with their sample: children by parent_entity_id (two levels) and
legacy SEQUENCING_RUN / EXPERIMENT_RUN entities whose own sample_accession
or samp_name fact names A, in any study the sample is or was linked to.
Moving: raw facts of the old home move to the new home (unless it already
has facts for that entity), as do the old home's entity relationships;
standardized values of the old home are dropped (re-mapping rebuilds
them). Every removal is written to curation_exclusions (rehomed /
unlinked / deleted), which the pipeline now checks before it creates or
links a sample (identity/entity_linking.py: sample_excluded_from_study),
and removes that study's identifiers equal to the sample or run accession.

Without --apply: plan only, read-only (mode=ro&immutable=1; safe on the
snapshot copy). Writes OUT/plan.csv, deletes.csv, missing_projects.csv,
seeds_missing_projects.csv, affected_studies.txt, summary.json.
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

PROJECT_TYPES = ("bioproject_accession", "ena_study_accession", "sra_study_accession")
PAPER_SOURCE = re.compile(r"identifier_scan|fulltext|pdf|supplement|text", re.I)
# identifier sources of the bug chain (SAMEA digits read as NCBI UIDs): a
# study holding a project only through these is not linked to its samples
CHAIN_SOURCES = ("external_identifier_sequence_accession_resolution", "ncbi_biosample")
PRJ = re.compile(r"^PRJ(?:NA|EB|DB)\d+$")
KEPT_REANALYSIS = "reanalysis link kept"
RUN_LEVELS = ("sequencing_run", "experiment_run")
csv.field_size_limit(10**9)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(sep=" ")


def chunks(xs, n=500):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def qmarks(xs) -> str:
    return ",".join("?" * len(xs))


def read_csv_col(path, col):
    if not path:
        return set()
    return {r[col] for r in csv.DictReader(open(path, newline="")) if r.get(col)}


# ---------------------------------------------------------------- plan

def load_tombstones(conn):
    blocked = collections.defaultdict(set)   # accession -> studies
    keep_link = collections.defaultdict(set)  # accession -> studies (rehomed, reanalysis link kept)
    for acc, sid, action, reason in conn.execute(
            "select accession, study_id, action, coalesce(reason,'') from curation_exclusions "
            "where level = 'sample' and action in ('deleted','unlinked','rehomed') "
            "and coalesce(accession,'') != '' and coalesce(study_id,'') != ''"):
        if action == "rehomed" and KEPT_REANALYSIS in reason:
            keep_link[acc].add(sid)
        else:
            blocked[acc].add(sid)
    for acc, sids in keep_link.items():
        sids -= blocked.get(acc, set())
    return blocked, keep_link


def load_entities(conn, accessions):
    ents = {}  # accession -> (entity_id, home)
    for ch in chunks(accessions):
        for eid, sid, acc in conn.execute(
                f"select entity_id, study_id, external_identifier from entities "
                f"where entity_level = 'sample' and external_identifier in ({qmarks(ch)})", ch):
            ents[acc] = (eid, sid)
    links = collections.defaultdict(dict)  # entity -> {study: relationship}
    for ch in chunks([e for e, _ in ents.values()]):
        for eid, sid, rel in conn.execute(
                f"select entity_id, study_id, coalesce(relationship_type,'') from entity_studies "
                f"where entity_id in ({qmarks(ch)})", ch):
            links[eid][sid] = rel
    return ents, links


def load_holders(conn, projects):
    holders = collections.defaultdict(list)  # project -> [(study, source, primary, relevance, created)]
    status = {}
    for ch in chunks(projects):
        for val, sid, src, prim, rel, canon, created in conn.execute(
                f"select ei.identifier_value, ei.study_id, coalesce(ei.source,''), ei.is_primary, "
                f"s.marine_relevance_status, s.canonical_status, s.created_at from external_identifiers ei "
                f"join studies s on s.study_id = ei.study_id "
                f"where ei.identifier_type in ({qmarks(PROJECT_TYPES)}) and ei.identifier_value in ({qmarks(ch)})",
                (*PROJECT_TYPES, *ch)):
            if canon == "merged":
                continue
            holders[val].append((sid, src, bool(prim), rel or "", str(created or "")))
            status[sid] = rel or ""
    return holders, status


def load_sample_citers(conn, accessions):
    """Studies whose paper text names the sample accession itself."""
    out = collections.defaultdict(set)
    for ch in chunks(accessions):
        for val, sid, src in conn.execute(
                f"select identifier_value, study_id, coalesce(source,'') from external_identifiers "
                f"where identifier_value in ({qmarks(ch)})", ch):
            if PAPER_SOURCE.search(src):
                out[val].add(sid)
    return out


def study_status(conn, studies):
    out = {}
    for ch in chunks(studies):
        for sid, rel in conn.execute(
                f"select study_id, marine_relevance_status from studies where study_id in ({qmarks(ch)})", ch):
            out[sid] = rel or ""
    return out


def make_plan(conn, true_projects, foreign, drop_projects, not_owners):
    t0 = time.time()
    blocked, keep_link = load_tombstones(conn)
    scope = sorted(set(true_projects) | set(blocked) | set(keep_link))
    ents, links = load_entities(conn, scope)
    print(f"plan: {len(scope):,} accessions in scope, {len(ents):,} sample entities "
          f"({len(blocked):,} accessions with a tombstone) ({time.time() - t0:.0f}s)", flush=True)
    all_prj = sorted({p for acc in ents for p in true_projects.get(acc, ())})
    holders, rel = load_holders(conn, all_prj)
    sample_citers = load_sample_citers(conn, sorted(ents))
    rel.update(study_status(conn, {s for e, _ in ents.values() for s in links[e]} - set(rel)))
    print(f"plan: {len(all_prj):,} projects, {sum(map(len, holders.values())):,} holder rows "
          f"({time.time() - t0:.0f}s)", flush=True)

    plan, deletes, missing = [], [], {}
    counts = collections.Counter()
    for acc, (eid, home) in ents.items():
        L = links.get(eid, {})
        blk = blocked.get(acc, set())
        P = true_projects.get(acc, [])
        if P:
            hs = [h for p in P for h in holders.get(p, [])]
            owners = sorted({(h[3] == "not_relevant", h[4], h[0]) for h in hs
                             if h[2] and not PAPER_SOURCE.search(h[1]) and h[0] not in blk and h[0] not in not_owners})
            owner_ids = [o[2] for o in owners]
            citers = ({h[0] for h in hs if PAPER_SOURCE.search(h[1])} | sample_citers.get(acc, set())
                      | keep_link.get(acc, set())) - blk
            # any other study holding the project, not through the chain (ENA,
            # GOLD, a seed, without the primary flag): keeps its link, is
            # never chosen as the new home
            holders_ok = {h[0] for h in hs if h[1] not in CHAIN_SOURCES} - blk
            if owner_ids:
                if (acc in foreign or home in blk) and home not in owner_ids:
                    new_home, kind = owner_ids[0], "rehome"
                else:
                    new_home, kind = home, "prune"
                keep = set(owner_ids) | citers | holders_ok | ({home} if kind == "prune" else set())
                keep -= blk
                remove = {s for s in L if s not in keep and s != new_home}
                if new_home != home or remove or new_home not in L:
                    plan.append(dict(accession=acc, entity_id=eid, kind=kind, from_home=home, to_home=new_home,
                                     remove=" ".join(sorted(remove)),
                                     keep=" ".join(sorted((set(L) & keep) - {new_home})),
                                     project=next((p for p in P if any(h[0] == new_home for h in holders.get(p, []))),
                                                  P[0])))
                    counts[kind] += 1
                else:
                    counts["ok"] += 1
                continue
            pj = next((p for p in P if PRJ.match(p)), P[0])
            # Not foreign in the export and its home holds the project in some
            # form (paper scan, GOLD/ENA without the primary flag): the home is
            # its owner. Only links that are neither home nor citer go; no
            # seed (106,549 such samples in the 2026-12-14 dry run).
            if acc not in foreign and home not in blk and any(h[0] == home for h in hs):
                remove = {s for s in L if s != home and s not in citers and s not in holders_ok}
                if remove:
                    plan.append(dict(accession=acc, entity_id=eid, kind="prune", from_home=home, to_home=home,
                                     remove=" ".join(sorted(remove)),
                                     keep=" ".join(sorted(set(L) - remove - {home})), project=pj))
                    counts["prune_home_holds"] += 1
                else:
                    counts["ok_home_holds"] += 1
                continue
            if pj in drop_projects:
                remove = {s for s in L if s not in citers and s not in holders_ok}
                if remove and remove == set(L):
                    deletes.append(dict(accession=acc, entity_id=eid, studies=" ".join(sorted(L)),
                                        reason=f"non-marine project {pj}, no owner"))
                    counts["delete_nonmarine"] += 1
                elif remove:
                    new_home = home if home not in remove else sorted(set(L) - remove)[0]
                    plan.append(dict(accession=acc, entity_id=eid, kind="drop_links", from_home=home,
                                     to_home=new_home, remove=" ".join(sorted(remove)),
                                     keep=" ".join(sorted(set(L) - remove - {new_home})), project=pj))
                    counts["drop_links"] += 1
                else:
                    counts["ok_citer_only"] += 1
                continue
            m = missing.setdefault(pj, {"project": pj, "samples": 0, "from_studies": set()})
            m["samples"] += 1
            m["from_studies"].add(home)
            counts["missing_owner"] += 1
            # blocked side links can go now; the home stays until the seed exists
            remove = {s for s in L if s in blk and s != home}
            if remove:
                plan.append(dict(accession=acc, entity_id=eid, kind="drop_blocked", from_home=home, to_home=home,
                                 remove=" ".join(sorted(remove)), keep=" ".join(sorted(set(L) - remove - {home})),
                                 project=pj))
            continue
        # no ENA project known: only the tombstones decide
        remove = {s for s in L if s in blk}
        if not remove:
            counts["ok_unknown"] += 1
            continue
        if remove == set(L):
            deletes.append(dict(accession=acc, entity_id=eid, studies=" ".join(sorted(L)),
                                reason="curation removed it from every study it is linked to"))
            counts["delete_tombstoned"] += 1
            continue
        rest = sorted(set(L) - remove, key=lambda s: (rel.get(s) == "not_relevant", s))
        new_home = home if home not in remove else rest[0]
        plan.append(dict(accession=acc, entity_id=eid, kind="tombstone", from_home=home, to_home=new_home,
                         remove=" ".join(sorted(remove)), keep=" ".join(sorted(set(rest) - {new_home})), project=""))
        counts["tombstone"] += 1
    print(f"plan: {dict(counts)} ({time.time() - t0:.0f}s)", flush=True)
    return plan, deletes, missing, counts, len(ents)


# ---------------------------------------------------------------- runs

def run_entities(conn, items):
    """items: [(accession, entity_id, studies)] -> {entity_id: [run entity ids]}."""
    out = collections.defaultdict(set)
    eids = [e for _, e, _ in items]
    frontier = {e: [e] for e in eids}
    for _ in range(2):
        nxt = collections.defaultdict(list)
        parent_of = {}
        for e, fs in frontier.items():
            for f in fs:
                parent_of[f] = e
        for ch in chunks(parent_of):
            for kid, par in conn.execute(
                    f"select entity_id, parent_entity_id from entities where parent_entity_id in ({qmarks(ch)})", ch):
                root = parent_of[par]
                out[root].add(kid)
                nxt[root].append(kid)
        frontier = nxt
    # legacy runs: their own sample_accession / samp_name fact names the sample
    by_study = collections.defaultdict(dict)
    for acc, eid, studies in items:
        for s in studies:
            by_study[s][acc] = eid
    for s, accs in by_study.items():
        for run, val in conn.execute(
                "select entity_id, raw_value from raw_facts where study_id = ? "
                "and fact_type_candidate in ('sample_accession','samp_name') and entity_id is not null "
                f"and entity_level in ({qmarks(RUN_LEVELS)})", (s, *RUN_LEVELS)):
            if val in accs and run != accs[val]:
                out[accs[val]].add(run)
    # children of legacy runs (experiment under a sequencing run and back)
    extra = {k: list(v) for k, v in out.items()}
    for root, kids in extra.items():
        for ch in chunks(kids):
            for (kid,) in conn.execute(
                    f"select entity_id from entities where parent_entity_id in ({qmarks(ch)})", ch):
                out[root].add(kid)
    return out


def entity_accessions(conn, eids):
    out = {}
    for ch in chunks(eids):
        out.update(conn.execute(
            f"select entity_id, coalesce(external_identifier,'') from entities where entity_id in ({qmarks(ch)})", ch))
    return out


# ---------------------------------------------------------------- apply

def record(conn, rows, run_label):
    ts = now()
    conn.executemany(
        "insert into curation_exclusions (curation_id, level, accession, entity_id, study_id, action, rule, reason, "
        "run_label, created_at) values (?,?,?,?,?,?,?,?,?,?)",
        [(f"CURAT-{uuid4().hex[:12]}", "sample", acc, e, s, action, rule, why, run_label, ts)
         for acc, e, s, action, rule, why in rows])


def unlink(conn, group, accs, studies):
    """Remove the links of `group` (a sample and its runs) to `studies`, with
    what those studies hold about them. Every statement leads with the
    entity index; `+study_id` keeps SQLite off the study_id indexes, which
    for a hub study would scan all of its rows once per sample."""
    g, s = qmarks(group), qmarks(studies)
    gs = (*group, *studies)
    sv = f"select standardized_value_id from standardized_values where entity_id in ({g}) and +study_id in ({s})"
    rf = f"select fact_id from raw_facts where entity_id in ({g}) and +study_id in ({s})"
    for sql in (
        f"delete from standardized_value_evidence where standardized_value_id in ({sv})",
        f"delete from validation_results where standardized_value_id in ({sv})",
        f"delete from standardized_values where entity_id in ({g}) and +study_id in ({s})",
        f"delete from standardized_value_evidence where fact_id in ({rf})",
        f"delete from validation_results where fact_id in ({rf})",
        f"delete from raw_facts where entity_id in ({g}) and +study_id in ({s})",
        f"delete from entity_relationships where from_entity_id in ({g}) and +study_id in ({s})",
        f"delete from entity_relationships where to_entity_id in ({g}) and +study_id in ({s})",
        f"delete from entity_studies where entity_id in ({g}) and +study_id in ({s})",
    ):
        conn.execute(sql, gs)
    values = sorted({a for a in accs.values() if a})
    if values:
        conn.execute(f"delete from external_identifiers where identifier_value in ({qmarks(values)}) "
                     f"and +study_id in ({s})", (*values, *studies))


def apply_plan(conn, plan, deletes, run_label):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from apply_curation import _ENTITY_DELETES  # noqa: E402

    conn.execute("create temp table if not exists cur_x (entity_id text primary key, accession text)")
    conn.execute("create index if not exists ix_entities_parent_entity_id on entities (parent_entity_id)")
    t0 = time.time()

    items = [(p["accession"], p["entity_id"],
              {p["from_home"], p["to_home"], *p["remove"].split(), *p["keep"].split()}) for p in plan]
    runs = run_entities(conn, items)
    run_acc = entity_accessions(conn, sorted({r for rs in runs.values() for r in rs}))
    print(f"apply: {len(plan):,} samples, {sum(map(len, runs.values())):,} run entities ({time.time() - t0:.0f}s)",
          flush=True)

    ts = now()
    done = 0
    for p in plan:
        eid, acc, h0, h = p["entity_id"], p["accession"], p["from_home"], p["to_home"]
        group = [eid, *sorted(runs.get(eid, ()))]
        accs = {eid: acc, **{r: run_acc.get(r, "") for r in group[1:]}}
        remove = sorted(set(p["remove"].split()) - {h})
        excl = []
        q = qmarks(group)
        if h != h0 or remove:
            # raw facts: an entity with none in the new home takes them from
            # the old home, else from the first removed study that has some
            sources = [s for s in [h0, *remove] if s != h]
            have = collections.defaultdict(set)
            for g, s in conn.execute(f"select distinct entity_id, study_id from raw_facts where entity_id in ({q}) "
                                     f"and +study_id in ({qmarks([h, *sources])})", (*group, h, *sources)):
                have[g].add(s)
            for g in group:
                if h in have[g]:
                    continue
                src = next((s for s in sources if s in have[g]), None)
                if src:
                    conn.execute("update raw_facts set study_id = ? where entity_id = ? and +study_id = ?", (h, g, src))
            # relationships: all of the old home's; within the sample's own
            # group (sample <-> its runs) from removed studies too
            if h != h0:
                for col in ("from_entity_id", "to_entity_id"):
                    conn.execute(f"update entity_relationships set study_id = ? where {col} in ({q}) "
                                 f"and +study_id = ?", (h, *group, h0))
            rest = [s for s in remove if s != h0]
            if rest:
                conn.execute(f"update entity_relationships set study_id = ? where from_entity_id in ({q}) "
                             f"and to_entity_id in ({q}) and +study_id in ({qmarks(rest)})", (h, *group, *group, *rest))
        if h != h0:
            # the old home's mapped values go; re-mapping the new home rebuilds them
            sv = f"select standardized_value_id from standardized_values where entity_id in ({q}) and +study_id = ?"
            conn.execute(f"delete from standardized_value_evidence where standardized_value_id in ({sv})", (*group, h0))
            conn.execute(f"delete from validation_results where standardized_value_id in ({sv})", (*group, h0))
            conn.execute(f"delete from standardized_values where entity_id in ({q}) and +study_id = ?", (*group, h0))
            conn.execute(f"update entities set study_id = ?, root_study_id = ?, root_status = 'determined', "
                         f"root_determined_at = ? where entity_id in ({q})", (h, h, ts, *group))
            note = "" if h0 in remove else f"; {KEPT_REANALYSIS}"
            excl.append((acc, eid, h0, "rehomed", "relink_owner", f"to {h} ({p['project']}){note}"))
        # home link for the sample and its runs; every other kept link is a shared one
        for g in group:
            cur = conn.execute("select relationship_type from entity_studies where entity_id = ? and study_id = ?",
                               (g, h)).fetchone()
            if cur is None:
                conn.execute("insert into entity_studies (entity_study_id, entity_id, study_id, relationship_type, "
                             "confidence, created_at, updated_at) values (?,?,?,?,?,?,?)",
                             (f"ENTST-{uuid4().hex[:12]}", g, h, "is_home_of", "structured_source", ts, ts))
            elif cur[0] != "is_home_of":
                conn.execute("update entity_studies set relationship_type = 'is_home_of', updated_at = ? "
                             "where entity_id = ? and study_id = ?", (ts, g, h))
            conn.execute("update entity_studies set relationship_type = 'shares_accession_with', updated_at = ? "
                         "where entity_id = ? and +study_id != ? and relationship_type = 'is_home_of'", (ts, g, h))
        if remove:
            unlink(conn, group, accs, remove)
            excl += [(acc, eid, s, "unlinked", f"relink_{p['kind']}", f"not an owner or citer of {p['project'] or acc}")
                     for s in remove]
        record(conn, excl, run_label)
        done += 1
        if done % 1000 == 0:
            conn.commit()
            print(f"  {done:,} / {len(plan):,} samples ({time.time() - t0:.0f}s)", flush=True)
    conn.commit()

    if deletes:
        ditems = [(d["accession"], d["entity_id"], set(d["studies"].split())) for d in deletes]
        druns = run_entities(conn, ditems)
        dacc = entity_accessions(conn, sorted({r for rs in druns.values() for r in rs}))
        for ch in chunks(deletes, 2000):
            conn.execute("delete from cur_x")
            rows = [(d["entity_id"], d["accession"]) for d in ch]
            rows += [(r, dacc.get(r, "")) for d in ch for r in druns.get(d["entity_id"], ())]
            conn.executemany("insert or ignore into cur_x values (?,?)", rows)
            for sql in _ENTITY_DELETES:
                conn.execute(sql)
            record(conn, [(d["accession"], d["entity_id"], s, "deleted", "relink_delete", d["reason"])
                          for d in ch for s in sorted(d["studies"].split())], run_label)
            conn.commit()
    print(f"apply: done, {len(plan):,} relinked, {len(deletes):,} deleted ({time.time() - t0:.0f}s)", flush=True)


# ---------------------------------------------------------------- main

def write_outputs(out, plan, deletes, missing, counts, n_ents, titles):
    out.mkdir(parents=True, exist_ok=True)
    cols = ["accession", "entity_id", "kind", "from_home", "to_home", "remove", "keep", "project"]
    with (out / "plan.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(plan)
    with (out / "deletes.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["accession", "entity_id", "studies", "reason"])
        w.writeheader()
        w.writerows(deletes)
    with (out / "missing_projects.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["project", "samples", "from_studies", "title"])
        for m in sorted(missing.values(), key=lambda m: -m["samples"]):
            w.writerow([m["project"], m["samples"], " ".join(sorted(m["from_studies"])), titles.get(m["project"], "")])
    with (out / "seeds_missing_projects.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["seed_id", "title", "doi", "pmid", "pmcid", "bioproject_accession", "ena_study_accession",
                    "sra_study_accession", "dataset_id", "repository", "url", "notes"])
        for p in sorted(missing):
            bp = p if PRJ.match(p) else ""
            ena = p if p.startswith("ERP") else ""
            sra = p if re.match(r"^[SD]RP\d+$", p) else ""
            w.writerow([f"relink-{p}", titles.get(p, ""), "", "", "", bp, ena, sra, "", "ena", "",
                        "seed_source=relink; reason=samples of this project have no owning study (relink-2026-12-14)"])
    affected = set()
    for p in plan:
        affected.update([p["from_home"], p["to_home"], *p["remove"].split()])
    for d in deletes:
        affected.update(d["studies"].split())
    (out / "affected_studies.txt").write_text("".join(f"{s}\n" for s in sorted(affected)))
    summary = {"sample_entities_in_scope": n_ents, "counts": dict(counts), "plan_rows": len(plan),
               "plan_by_kind": dict(collections.Counter(p["kind"] for p in plan)),
               "links_removed": sum(len(p["remove"].split()) for p in plan),
               "deletes": len(deletes), "missing_projects": len(missing),
               "missing_samples": sum(m["samples"] for m in missing.values()),
               "affected_studies": len(affected)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--true-projects", required=True, help="CSV accession,projects (space-separated)")
    ap.add_argument("--audit", required=True, help="CSV with samp_name: samples foreign in the export")
    ap.add_argument("--drop-projects", action="append", default=[], help="CSV with a project column (non-marine)")
    ap.add_argument("--not-owners", help="CSV with a study_id column: never an owner (papers holding others' data)")
    ap.add_argument("--titles", action="append", default=[], help="CSV project,title")
    ap.add_argument("--out", required=True)
    ap.add_argument("--run-label", default="relink-2026-12-14")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    true_projects = {r["accession"]: r["projects"].split()
                     for r in csv.DictReader(open(a.true_projects, newline="")) if r["projects"]}
    foreign = read_csv_col(a.audit, "samp_name")
    drop = set().union(*(read_csv_col(f, "project") for f in a.drop_projects)) if a.drop_projects else set()
    not_owners = read_csv_col(a.not_owners, "study_id")
    titles = {}
    for f in a.titles:
        titles.update({r["project"]: r["title"] for r in csv.DictReader(open(f, newline=""))})
    print(f"inputs: {len(true_projects):,} samples with projects, {len(foreign):,} foreign, {len(drop):,} drop "
          f"projects, {len(not_owners):,} not-owner studies", flush=True)

    if a.apply:
        conn = sqlite3.connect(a.db, timeout=600)
    else:
        conn = sqlite3.connect(f"file:{a.db}?mode=ro&immutable=1", uri=True)
    plan, deletes, missing, counts, n_ents = make_plan(conn, true_projects, foreign, drop, not_owners)
    write_outputs(Path(a.out), plan, deletes, missing, counts, n_ents, titles)
    if a.apply:
        apply_plan(conn, plan, deletes, a.run_label)
    conn.close()


if __name__ == "__main__":
    main()
