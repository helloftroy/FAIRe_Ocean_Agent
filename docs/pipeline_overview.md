# How the FAIRe ocean eDNA dataset was built

Written 2026-12-01. One place for the whole process, from finding studies
to the final export and its checks, as a basis for the methods section
and a flowchart. Details live in the code and in four working notes,
linked from each section:

- `README.md`: the development log, milestone by milestone;
- `data_integrity_audit.md`: the contamination audit and curation;
- `correct_to_faire.md`: the strict FAIRe correction and validation;
- `explore.md`: the analyses, the 20-paper check and the LLM rerun.

Studies per discovery source: section 1d (cluster job
`cluster/run_source_counts.sbatch`, run 2026-12-01).

## 0. The pipeline at a glance

Draft for the flowchart (Mermaid; paste into any Mermaid viewer):

```mermaid
flowchart TD
  subgraph D[1. Discovery: find candidate studies]
    S1[Seed DOI list<br/>mdp_dois_links: 3,624 DOIs]
    S2[Repository crawls<br/>MGnify, ENA, Qiita, MG-RAST,<br/>JGI GOLD, CNCB GSA]
    S3[Paper linking<br/>repository publication fields,<br/>Europe PMC text-mined accessions,<br/>Crossref / OpenAlex]
    S2 --> S3 --> SEEDS[Seed CSVs]
    S1 --> SEEDS
  end
  SEEDS --> ING[2. Ingest seeds: one Study per seed,<br/>merge on shared identifiers]
  ING --> RES[3. Resolve identifiers<br/>Crossref, Europe PMC, OpenAlex, DataCite,<br/>NCBI BioProject/BioSample, ENA]
  RES --> EXP[Expansion: papers citing a BioProject or BioSample,<br/>accessions found in papers]
  EXP --> ING
  RES --> REPO[4. Repository metadata<br/>BioSamples, ENA runs, GOLD / MG-RAST / CNCB enrichment]
  RES --> TEXT[5. Paper text<br/>Europe PMC open-access XML, open-access PDFs,<br/>user-supplied PDFs]
  TEXT --> RX[Regex search + primer citations]
  TEXT --> LLM[Qwen3-4B-Instruct on vLLM<br/>verbatim-quote check]
  REPO --> MAP[6. Map raw facts to FAIRe v1.0.2]
  RX --> MAP
  LLM --> MAP
  MAP --> CUR[7. Integrity audit + curation<br/>remove non-marine and foreign samples,<br/>fill capped BioSamples, remap]
  CUR --> EXPORT[8. Export + strict FAIRe correction<br/>rules R01-R25]
  EXPORT --> VAL[9. Validation<br/>profiler, FAIRe-fier spot check]
  VAL --> AN[10. Analysis<br/>fill figure, funnel, dataset overview]
  AN --> CHK[11. Second check<br/>20-paper hand check, regex/mapping fixes,<br/>Codex/Claude re-extraction of all papers]
  CHK -. loader + remap, pending .-> MAP
```

Final dataset (export of 2026-11-30, `data/snapshots/faire_2026-11-30_strict/`):

| | Count |
|---|---|
| Studies in the database before curation (Nov 9) | 10,100 |
| Studies in the export | 7,102 (7,546 study × assay rows) |
| Distinct project accessions | 3,769 |
| Samples | 439,045, in 4,883 studies |
| Sequencing libraries | 386,851, in 3,291 studies |
| Studies with neither samples nor runs | 2,262 |
| Paper access (all 10,100 studies) | full text 5,165; paywalled 1,131; no linked paper 3,804 |

## 1. Discovery: finding candidate studies

Two routes produce **seeds**: rows of identifiers (DOI, PMID, PMCID,
BioProject, ENA/SRA study, dataset ID) that the main pipeline turns into
studies. Every seed row is kept in the database as a raw fact
(`raw_field_name = seed_row`) with its source in the `notes` field
(`seed_source=ena; seed_status=...`), so each study's origin can be
counted.

### 1a. Paper-first: the seed DOI list

- `mdp_dois_links.md` (the user's starting list): 3,624 DOIs, converted to
  `cluster/seeds_mdp_full.csv` (seed IDs `mdp-0001` ...). Small subsets
  (5, 15, 50 papers) were used to test each stage first
  (`cluster/seeds_five_papers.csv` etc.).
- A durable exclude list (`cluster/excluded_dois.csv`) keeps papers the
  user rejected out of every rerun.

### 1b. Data-first: repository crawls (`src/fair_ocean_agent/seed_discovery/`)

Each crawler stores what it sees in its own SQLite database, classifies
records as marine or not, links them to papers where it can, and exports
the accepted records as a seed CSV (`scripts/*_seeds_to_csv.py`). Added
in this order (git history):

| Source | Added | What is crawled | Marine / relevance filter | Seed CSV script |
|---|---|---|---|---|
| **MGnify** (EBI) | 2026-08-21 | MGnify studies (API v2) | biome lineage, title and abstract must not match a reject list (human, clinical, gut, oral, skin, animal hosts, livestock, built environment, food / fermented); experiment type amplicon, metagenomic or metatranscriptomic | `mgnify_seeds_to_csv.py` |
| **ENA** | 2026-08-21 | ENA portal: studies and their read runs | three tiers. High: ENA marine tags (marine, coastal/brackish). Medium: taxonomy trees of marine metagenome taxa (NCBI 408172, 412755, 1561972). Low: free-text terms (marine, ocean, seawater, estuary, mangrove, coral reef, deep sea, hydrothermal vent, sea ice ...). Also records whether reads are downloadable | `mgnify_seeds_to_csv.py` (shared DB) |
| **Europe PMC bulk** | 2026-08-24 | Europe PMC's text-mined accession files (BioProject, BioSample, metagenomics, GCA, GenBank, RefSeq) and the PMID-PMCID-DOI table | none; used to link repository records to papers | (linking only) |
| **JGI GOLD** | 2026-08-24 | GOLD downloads: studies, biosamples, sequencing and analysis projects | marine terms on ecosystem fields, environmental sequencing strategies | `gold_seeds_to_csv.py`; publications via `resolve_gold_primary_publications.py` and a BioProject publication search |
| **Qiita** | 2026-08-26 | Qiita public studies, samples, preparations | marine and environment term lists with a reject list, on study and sample fields | `qiita_seeds_to_csv.py` |
| **CNCB GSA** (China) | 2026-08-26 | GSA projects (PRJCA), samples, experiments | marine term matching | `cncb_gsa_seeds_to_csv.py` |
| **MG-RAST** | 2026-08-26 | MG-RAST projects, samples, datasets | marine and environment term lists with a reject list | `mgrast_seeds_to_csv.py` |

**Linking data to papers** (`publication_resolver.py`, `local_epmc.py`):
publication fields in the repository record first, then Europe PMC
text-mined accession links (a paper that cites the accession), then
title matching through Crossref / OpenAlex. Each link gets a match method
and a confidence (`very_high`, `high`, ...). Records with no paper are
kept as seeds too, with `seed_status = sequence_data_found_no_paper`:
these become the "no linked paper" studies.

The design is broad on purpose: discovery keeps anything environmental
that is not clearly human, clinical, animal-host or food, and the
marine screen is done later, per sample (section 7).

### 1d. How many studies came from each source

From `cluster/run_source_counts.sbatch` (2026-12-01, read-only on the
cluster database; output in `data/audits/source_counts/`) and
`scripts/explore/source_table.py` (joins it with the 2026-12-04 export, after the LLM rerun; the 11-30 export had 7,102 studies, 2,653 / 91 for the DOI list / Qiita;
`source_table.csv`).

**Repository crawl funnel** (seed-discovery databases):

| Source | Records crawled | Kept as marine / environmental seeds | Seeds with a linked paper |
|---|---|---|---|
| ENA | 14,546 studies (624,866 runs), all marine-tagged | 14,546 | ~5,400 complete with paper, ENA and MGnify together (11,911 "sequence data, no paper") |
| MGnify | 2,791 studies accepted | 2,791 | (in the ENA figure above) |
| JGI GOLD | 63,803 studies, 233,504 biosamples, 261,544 sequencing projects | 1,688 studies with a marine term (34,653 biosamples high confidence) | 1,618 primary DOI resolved; 823 reanalysis-only; 596 ambiguous |
| Qiita | 850 studies (140,987 samples) | 229 (59 high, 170 medium; 621 not marine) | 99 |
| CNCB GSA | 2,883 projects (38,395 samples) | 2,611 (2,332 high, 279 medium) | 824 (757 projects not yet processed) |
| MG-RAST | 3,642 projects (2,476 not yet processed) | 780 | 23 (+7 PMID only) |

**Studies in the main database and in the final export** (10,100
studies; a study can have several sources):

| Source | Studies (any source) | Only this source | Flagged not relevant | In export (any) | In export, only this source | Samples in export (only this source) |
|---|---|---|---|---|---|---|
| Seed DOI list (mdp) | 3,228 | 3,149 | 20 | 2,433 | 2,357 | 119,773 |
| ENA | 1,372 | 1,337 | 2 | 1,347 | 1,314 | 82,876 |
| MGnify | 230 | 207 | 65 | 160 | 140 | 9,639 |
| JGI GOLD | 1,923 | 1,859 | 709 | 1,188 | 1,130 | 137,345 |
| Qiita | 197 | 181 | 101 | 89 | 77 | 23,060 |
| CNCB GSA | 2,549 | 2,536 | 953 | 1,596 | 1,585 | 33,129 |
| MG-RAST | 0 | 0 | 0 | 0 | 0 | 0 |
| Small hand lists ("usual", "m3") | 7 | 1 | 1 | 6 | 1 | 622 |
| Citation expansion (PubMed cites a BioProject) | 143 | 143 | 0 | 133 | 133 | 354 |
| No seed row (566 merged into another study) | 575 | 575 | 0 | 39 | 39 | 304 |
| Several sources | 112 | | | | 104 | 31,943 |
| **Total** | **10,100** | | **1,840** | | **6,880** | **439,045** |

A sample counts once, under the first of its studies that is in the
export. Notes:
- Figure: `figures/study_sources.{pdf,png}` (`scripts/explore/plot_sources.py`).
- The seed DOI list gives the most studies (2,357 in the export) but
  JGI GOLD the most samples (137,345). ENA-first seeds keep almost all
  their studies (1,347 of 1,372); GOLD, CNCB, MGnify and Qiita lose
  30-50% to the marine curation.
- **MG-RAST seeds were never loaded** into the main database (780 seeds in
  its seed database, 0 studies). Only 1,372 of the 14,546 ENA seed
  studies are in the main database: which subset was ingested is not
  recorded here (to check).
- Overlap between sources is small (112 studies have two or more).

### Counts from the August copies (superseded)

- ENA + MGnify seed CSV of 2026-08-25: 8,198 seeds (ENA 5,395, MGnify
  2,791).

### 1c. Expansion inside the main pipeline

After a study's identifiers are resolved, the pipeline can find more
studies (`workflow/handlers.py`):

- **Citation expansion** (`DISCOVER_CITING_STUDIES`): for each BioProject
  and BioSample, ask PubMed which papers cite it; each citing paper
  becomes a new study (`discovery_depth` = parent + 1, with a depth cap).
  At full scale this was about 890,000 lookups for ~10,000 seed studies,
  so it was **paused on 2026-10-13** (`FAIR_OCEAN_CITATION_EXPANSION_ENABLED=0`)
  to finish the studies already found.
- **Accessions in papers**: BioProject / SRA / CNCB / Zenodo / Dryad ...
  accessions found in a paper's text or PDF are resolved and attached.
- **Primer reference studies** (`DISCOVER_PRIMER_REFERENCE_STUDIES`):
  a task type that follows primer citations.

Citation expansion added 143 studies (all `discovery_depth` 1, trigger
`bioproject_pubmed_citation`) before it was paused; 133 are in the
export, but they hold only 354 samples, as citing papers mostly reuse
data already counted under the original study.

## 2. Ingest and identity

- `fair-ocean ingest-seeds` (`discovery/seed_loader.py`): one Study per
  seed, merged into an existing study when an identifier matches exactly.
- `identity/resolution.py` (`resolve_or_create_study`): every later merge
  decision goes through one function with three evidence tiers
  (structured API relation > regex-matched then API-verified accession >
  LLM prose claim) and a date / location consistency check.
- Studies that share samples (one dataset reanalysed by several papers)
  form a connected component. A component must **settle** (all discovery
  done) before mapping runs, and the earliest paper becomes the samples'
  "home" study (root-paper rule).

Problems found later (section 7): merges through DataCite "cites"
relations and a BioSample accession bug chained unrelated studies
together; both were fixed in code and cleaned out of the data.

## 3. Repository metadata (structured facts)

- **NCBI BioProject / BioSample** (E-utilities): per-sample attributes
  (date, depth, lat/lon, ENVO terms, MIxS fields ...). Capped at 300
  BioSamples per BioProject during discovery; the cap was filled later
  for kept marine projects (section 7).
- **ENA** read runs: library strategy, instrument, layout, file
  accessions and checksums (NCBI SRA is not used separately; ENA mirrors
  it with cleaner JSON). Capped at 500 runs per study.
- **Enrichment backfills** from GOLD, MG-RAST and CNCB GSA: physicochemical
  and environmental sample fields (`scripts/apply_*_physicochemical_enrichment.py`).
- Data repositories with adapters: DataCite, Zenodo, Dryad, Figshare,
  PANGAEA, BCO-DMO, OSF, OBIS, GBIF, Qiita (`src/fair_ocean_agent/sources/`).

Every value is stored as a raw fact with its source, locator and evidence;
raw facts are never overwritten (a refresh adds a new source snapshot).

## 4. Paper text

- **Europe PMC open-access full text** (JATS XML) for papers with a PMCID;
  never a paywalled source. Cached on the cluster.
- **Open-access PDFs fetched automatically** (`scripts/auto_fetch_missing_pdfs.py`,
  from 2026-08-20), and **PDFs supplied by the user** for papers without
  open access (`data/local_pdfs`, `auto_fetched_pdfs`, `new_pdfs_2026-11-12`;
  named by DOI). 940 local PDFs as of 2026-11-30.
- **Section selection** (`extraction/sections.py`, `extraction/pdf.py`):
  Methods-like sections only (Methods, Sampling, DNA extraction,
  Sequencing, Bioinformatics, Data availability ...), within a character
  budget. Since 2026-11-30, a PDF with no recognisable Methods heading
  sends its primer / PCR / control sentences instead (fires for 192 of
  940 PDFs; 107 of them sent nothing before).
- `scripts/classify_papers.py` records each paper's sample-data status;
  `scripts/faire_strict/study_access.py` gives the access classes above.

## 5. Extraction from paper text

Three passes, all requiring a verbatim quote that is checked against the
source text before a fact is stored (`extraction/evidence.py`): a
paraphrased or invented quote is dropped.

1. **Deterministic search** (`extraction/search_flags.py`): regular
   expressions for primer names and sequences, target gene, assay type
   (metabarcoding or not), sequencing kit, and flags that gate the LLM
   checklist (for example, PCR questions only when PCR is mentioned).
2. **Primer reference citations** (`extraction/publication_metadata.py`):
   the citation given for each primer, resolved against the reference
   list.
3. **LLM extraction** (`extraction/text.py`, `extraction/faire_fields.py`):
   a checklist of ~70 atomic method concepts grouped like FAIRe (DNA
   extraction, PCR, controls, sequencing, bioinformatics, taxonomy).
   - **Model: Qwen3-4B-Instruct-2507**, served with **vLLM** on the
     cluster GPUs (Ollama `qwen3:4b-instruct-16k` locally; Ollama did not
     work on the cluster). Temperature 0, JSON output.
   - Chosen from a benchmark of 6 local models (qwen2.5:3b,
     qwen3:4b-instruct, gemma3:4b, phi4-mini, llama3.2, granite3.3:8b) on
     hand-labelled gold cases plus 39 real papers: Qwen3-4B had F1 0.73
     on the gold cases; the next best was far lower (README, "Model
     comparison").
   - Prompt history: v2 asked for FAIRe field names directly; v3 switched
     to plain names with an optional FAIRe hint; v8 fixed the real context
     limit (16k) and collapsed per-topic passes into one, about 12-15×
     faster.
   - An LLM-judged quote search fills single fields such as negative
     controls (`neg_cont_0_1`).
   - Fields the NOAA FAIRe checklist marks "No LLM" (platform, instrument)
     are not asked of the model.
   - Run on the cluster in shards (each GPU job on its own SQLite copy,
     merged afterwards), about 9 minutes per paper.

## 6. Mapping to FAIRe

`mapping/rules.py` + `mapping/faire.py` (`MAP_FAIRE` task): a rules table
turns raw facts into FAIRe v1.0.2 standardized values, with transforms,
units and vocabularies, keeping the link to the evidence
(`standardized_value_evidence`). Project-level terms collect values from
sample- and run-level facts. Mapping waits until a study's component has
settled.

- 2026-11-10 audit: 10,412 raw field names, only 64 mapped at sample
  level. 134 candidate rules were reviewed and 112 added (ENA spellings of
  lat/lon/date/depth/country, MIxS-named attributes).
- 2026-11-30: rules for BioSample MIMARKS `pcr primers`, `target gene`,
  `target subfragment`, and paper instrument names to ENA model names.

## 7. Integrity audit and curation (`data_integrity_audit.md`)

Found on the Nov 9 snapshot, fixed in code, then applied to the data:

- **Contamination chain**: SAMEA/SAMD accessions sent to NCBI as numeric
  IDs fetched unrelated BioSamples, whose BioProjects were then attached
  (499 studies, 539,431 of 1,009,474 samples affected).
- **DataCite "related" DOIs merged studies** (one study held 448 papers).
- **No marine screen** had been applied; a per-sample classifier
  (organism, host, isolation source, env_broad_scale) was built
  (`scripts/marine_audit.py`). Freshwater stays; estuarine and brackish
  count as marine.
- **Mapping never ran** for 4,029 studies (settle tasks never claimed).
- **Curation** (`scripts/apply_curation.py`, final plan): deleted ~598k
  samples (non-marine by their own evidence 367,325; foreign bug chain
  173,029; non-marine projects 52,769; manual review 5,535; hub projects
  2,637) and their runs, unlinked 178,220 links, dropped 6,848 study ×
  project links, flagged 1,712 studies not relevant (export skips them;
  reversible). 278 BioProjects were reviewed by hand.
- **Cap fill**: BioSamples past the 300 cap fetched for 264 kept marine
  projects (`scripts/fill_capped_projects.py`), then a full remap.

## 8. Export and strict FAIRe correction (`correct_to_faire.md`)

- `fair-ocean export-faire` (sharded, ~20 min) writes one CSV per FAIRe
  table (projectMetadata, sampleMetadata, experimentRunMetadata).
- `scripts/faire_strict/correct_to_faire.py` makes the strict copy:
  rules R01-R25 (template columns and order, ` | ` separator, INSDC
  missing-value terms, numbers and units, controlled vocabularies, ENVO
  and OBI terms, INSDC geo_loc_name, ISO 8601 durations ...). Every change
  is logged with its rule; anything removed from a FAIRe column goes to an
  `extras_` file, so nothing is lost. Values that cannot be mapped without
  guessing become `other: <original>`.
- Deliberate deviations: `checkls_ver 1.0.2`, `lib_layout none`, `µL`.
- References pinned with versions and checksums in `reference/`.

## 9. Validation

- **Profiler** (`profile_export.py`): no non-conforming values besides the
  three deliberate ones.
- **FAIRe-fier** (CSIRO's official validator, commit 15a24a9) on 30 random
  studies (1,289 samples): every error traces to a known decision or a
  validator limitation (`correct_to_faire.md`, Status 2026-11-30).
- **Source counts** (2026-12-01): `cluster/run_source_counts.sbatch`
  writes `data/audits/source_counts/`; results in section 1d.

## 10. Analysis (`explore.md`)

- **Fill figure**: share of each FAIRe term present, with "not reported"
  split into paywalled / no paper / full text read.
- **Reproducibility funnel**: of 1,756 amplicon studies (ENA library
  strategy AMPLICON) with samples, 75 (4.3%) report all ten basics; 6.2%
  of the 1,200 with full text. A primer counts as reported when its name
  or sequence is given.
- **Dataset overview** (map, years, markers, sample types).

## 11. Second check of the extraction (2026-11-30 →)

- **20-paper hand check** (`explore.md` A2b): 16 of 20 papers report
  their primers, but 0 of 20 had a sequence in the export. Causes: regex
  misses, PDF glyph damage, unmapped BioSample attributes, a section
  splitter that sent Results instead of Methods, and 4 non-amplicon papers
  labelled metabarcoding.
- **Fixes** (committed, A2d): primer name and sequence regexes, PDF glyph
  repair, Methods-sentence recovery, non-amplicon guard, primer citation
  matching, MIMARKS primer / target gene mapping, paper instrument names.
- **Re-extraction of all full-text papers** (A2e): a bundle of 3,600
  papers (Methods text + regex hints, built read-only on the cluster) is
  read by **OpenAI Codex** (gpt-5.6-sol, low reasoning effort, 10 papers
  per session, run unattended by `scripts/llm_rerun/run_codex_batches.py`).
  Each paper gives one JSON file: study kind, each sequenced marker with
  primers and PCR conditions, and 17 method fields, every value with a
  verbatim quote that `validate_result.py` checks. Reviewed in batches by
  Claude against the hand check (`audit_results.py`); rules tightened
  after each review. Status 2026-12-01 13:10: 558 of 3,600 done. The rest may
  go to the **Claude API** (Sonnet, batch) when the Codex allowance runs
  out.
- **Still to do**: a loader that writes the results as new raw facts and
  retires the old LLM and regex facts (needs the user's approval), then a
  remap, re-export and new figures.

## 12. Open questions for the write-up

**Pinned until the full draft is done (user, 2026-12-01; deadline next
week):** the MG-RAST and ENA questions below. User's guesses: MG-RAST seeds
were loaded but overlap other sources; many ENA seed studies were not
marine.

- Why MG-RAST's 780 seeds were never loaded, and which 1,372 of the
  14,546 ENA seed studies were (section 1d).
- What the small "usual" (6 studies) and "m3" (1 study) seed lists were.
- Whether the data repository adapters (Zenodo, Dryad, PANGAEA ...)
  contributed studies or only links.
- Side folders not covered here (`omdb_search/`, `phac_recovery/`,
  `gopc_mag_archive_probe/`, `temstapro/`): what they were for.
