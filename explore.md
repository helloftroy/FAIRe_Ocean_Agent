# Exploring the FAIRe dataset: figure and deep-dive ideas for the paper

Started 2026-11-30. Working notes for the paper. Each idea gives the question,
the data that answers it, a first result where one was cheap to get, the
caveats, and the cost.

The paper has two messages:
1. Papers and repositories often leave out the details needed to repeat a
   study or reuse its data.
2. Methods differ between studies and over time, in ways that matter
   when data are combined.

## The dataset

Final strict-FAIRe copy: `data/snapshots/faire_2026-11-30_strict/`, exported
2026-11-30 after curation, the BioSample fill, the remap and the host_species
fix.

| | Count |
|---|---|
| Studies | 7,102 |
| Study × assay rows (projectMetadata) | 7,546. 231 studies have 2–21 assays. |
| Distinct project accessions (PRJ*/ERP/SRP/DRP) | 3,769 |
| Samples (sampleMetadata) | 439,045 |
| Studies with ≥1 sample | 4,883. Median 18 samples; max 20,296; 1,093 studies have 1 sample. |
| Samples linked to more than one study | 38,435 |
| Sequencing libraries (experimentRunMetadata) | 386,851, in 3,291 studies |
| Studies with neither samples nor runs | 2,262 |
| Paper access (all 10,100 studies) | full text 5,165; paywalled 1,131; no linked paper 3,804 |

**Validation.**
- Our profiler finds no non-conforming values beyond the three deliberate
  ones: `checkls_ver 1.0.2`, `lib_layout none` and `µL`.
- FAIRe-fier spot check (30 random studies, 1,289 samples): see
  `correct_to_faire.md`, Status 2026-11-30.

**Fill figure (final, revised 2026-11-30 evening).**
`data/snapshots/faire_strict_work/fill_summary_2026-11-30/fill_ecology.{pdf,svg,png}`.

Decision (user, 2026-11-30): keep the full denominator (panel b: all 7,546
study × assay records) and instead show *why* a value is missing. Each
bar now has five parts: FAIRe value | other: | not reported, paper
paywalled | not reported, no paper (no publication linked) | not reported
although the full text was read (this last part also holds the few
"not applicable" cells). `plot_fill.py` reads the existing
`missing_no_publication` column of `fill_summary.py`.

Shares of the 7,546 records (present / paywalled / no paper / full text
read but missing):

| Term | Present | Paywalled | No paper | Missing despite full text |
|---|---|---|---|---|
| target_gene | 41.4 | 12.8 | 33.3 | 12.5 |
| pcr_primer_forward | 11.5 | 12.8 | 33.3 | 42.4 |
| neg_cont_0_1 | 24.3 | 12.7 | 32.8 | 30.2 |
| platform | 64.9 | 10.5 | 15.9 | 8.7 |
| instrument | 49.0 | 10.5 | 16.0 | 24.5 |

Samples (n = 439,045): decimalLatitude 68.8 / 1.1 / 8.0 / 22.1;
nucl_acid_ext_kit 42.8 / 4.1 / 19.3 / 33.8; size_frac 23.6 / 4.0 / 19.1 /
53.3.

The "missing despite full text" part is the one to check for mapping
misses (user's bet: the instrument gap is not the only one). Primers at
42.4% are the first suspect; A2 (where each detail lives) and a manual
check of ~20 full-text papers with no primer value will tell paper
silence apart from extraction/mapping misses.

Superseded version: `with_data/` (panel b only studies with deposited
data, 5,379 rows from 4,883 studies, `fill_summary.py --with-data-only`).

The 2,262 studies left out are papers with no linked data:
- 1,259 have full text;
- 592 are paywalled;
- 411 have no paper either.

With the new denominator, most method terms barely move (primers 11.7 /
13.1%, negative controls 24.8%). Platform rises from 64.9 to 76.0% and
instrument from 49.0 to 68.7%, because these come from run records, which
the no-data papers lack.

That 1,259 full-text papers have no deposited data we could link is a
finding in its own right (see A1).

**Per-study table for everything below.**
`data/snapshots/faire_strict_work/explore/study_table.csv`, made by
`scripts/explore/study_table.py`. It has one row per study:
- sample and run counts;
- median sampling year;
- paper access;
- project-level methods;
- the most common sample type, kit, pore size and storage;
- mean lat/lon;
- two completeness scores: the share of 17 key sample terms and of 15 key
  method terms that the study reports anywhere.

"Year" below is the **median sampling year** (eventDate). Only 3,326
studies have one, and publication year is not in the export. Periods after
2023 are small (142 studies).

---

## User feedback (2026-11-30)

- **Keep:** the funnel (A1).
- **Not interesting:** the paywall comparison (A3) and the method shifts
  (B1–B3). Keep them only as supporting numbers.
- **Wanted:** a breakdown of what kinds of samples the dataset holds
  (location, year, marker, sample type). This is figure O1 below.

## O1b. Overview figure with density maps (2026-12-01)

The user found the hexagon version (commit 62a63f9) too low-resolution;
it was removed. The overview figure now has five panels and is written to
the top-level `figures/` folder (git-ignored):
`figures/dataset_overview.{pdf,svg,png}` and
`figures/dataset_overview_counts.csv`, made by
`scripts/explore/plot_dataset_overview.py STRICT_DIR figures`.

- a. one dot per 0.1° location, coloured by samples there (blue, log);
- b. the same dots coloured by independent studies there (orange, log;
  distinct home studies, so a shared sample counts once);
- c. collection year; d. sample type; e. marker (unchanged from O1).

Denser dots are drawn on top. 15,735 locations, 301,362 samples with
coordinates (137,683, 31%, without), 2,789 home studies. The counts CSV
now has one `a_b_location` row per location with its samples and studies.

Hot spots from the earlier 3° hexagon count (still valid at that scale):
of the 131 hexagons with >= 500 samples, only 13 come from one or two
studies, so large sample counts mostly mean many groups. Most-studied
cells (centre lon, lat: studies / samples): northern Gulf of Mexico
(-90.0, 27.4) 148 / 866, many studies with few samples each (check
whether a shared default coordinate is involved); Bermuda / BATS
(-64.5, 31.3) 133 / 8,167; Hong Kong / Pearl River (114.0, 22.2)
66 / 8,790; San Diego 60 / 7,383; Los Angeles 53 / 3,495; Florida Keys
50 / 3,397; Monterey Bay 48 / 3,052; San Francisco 44 / 2,257.

## O1. Dataset overview: what kinds of samples (done)

`data/snapshots/faire_strict_work/explore/dataset_overview.{pdf,svg,png}`
(counts in `dataset_overview_counts.csv`), made by
`scripts/explore/plot_dataset_overview.py`. All four panels count samples
(439,045). A shared sample counts once, under its home study.

- **a. Map.** 15,735 distinct locations at 0.1°, covering 301,362 samples.
  137,683 samples (31%) have no coordinates. Cruise tracks are visible:
  Tara, Malaspina, and the GO-SHIP / Bio-GO-SHIP lines. There are dense
  clusters in North America, Europe and China, and many inland points
  (lakes, rivers, aquifers).
- **b. Collection year (eventDate).** Most samples are from 2010–2022, with
  a peak in 2017 (about 42,600).
  - 7,537 are from before 1990. The genuine ones run back to the 1820s, with
    a cluster in the 1950s–60s, probably museum, herbarium or core material.
  - 7 have impossible future dates: 2027 (1) and 2059 (6).
  - 71,017 (16%) have no date.
- **c. Sample type.** Classes come from env_medium, then env_local_scale and
  env_broad_scale, then host_species, using keyword rules in the script.

  | Sample type | Samples | % |
  |---|---|---|
  | Seawater | 126,584 | 29 |
  | Estuarine & brackish water | 9,108 | 2 |
  | Freshwater | 27,102 | 6 |
  | Water, habitat not stated | 13,259 | 3 |
  | Marine sediment | 31,302 | 7 |
  | Estuarine & freshwater sediment | 17,695 | 4 |
  | Sediment, habitat not stated | 7,006 | 2 |
  | Host-associated | 65,842 | 15 |
  | Vents, seeps & subsurface | 17,507 | 4 |
  | Soil, biofilm & other | 36,059 | 8 |
  | Controls | 3,036 | 1 |
  | Not reported | 84,545 | 19 |

  "Soil, biofilm & other" also holds junk values ("other: 2225",
  "other: K:DNA_bank", "environmental system"), so it means "other or
  unclear".
- **d. Marker gene.** This is the study's target_gene(s), applied to each of
  its samples.

  | Marker | Samples | % |
  |---|---|---|
  | 16S rRNA | 105,835 | 24 |
  | 18S rRNA | 10,864 | 2 |
  | ITS | 6,073 | 1 |
  | COI | 1,885 | <1 |
  | 12S rRNA | 922 | <1 |
  | 23S / 28S rRNA | 695 | <1 |
  | Other marker | 4,751 | 1 |
  | Several markers | 78,893 | 18 |
  | Metagenome (no marker) | 56,351 | 13 |
  | Not reported | 172,776 | 39 |

  "Not reported" is large because target_gene is a paper-level term: no
  paper, or a paywalled one, means no marker.

Possible follow-ups:
- A per-sample marker using sample-level assay_name, which is 49% filled.
- Sample type × marker and sample type × year as small multiples.
- Studies, not samples, as the unit, as a second version: a few giant
  studies dominate the sample counts.

## A. What is missing (reproducibility and reuse)

### A1. The reproducibility funnel (headline figure)

**Script:** `scripts/explore/funnel.py`. Output:
`data/snapshots/faire_strict_work/explore/funnel_paperdef/funnel.{pdf,svg,png,csv}`.

**First version (2026-11-30).** The population is studies with samples
whose assay_type contains "metabarcoding": 1,472 studies, all with a
full-text paper, because assay_type is read from the paper.

**Rules:**
- A study reports a term if any of its samples or assay rows has it (the
  lenient, best-case reading).
- Pore size counts only for water studies (475). Other studies count as
  satisfied, so the pale pore-size bar (87%) includes them.

**Result:** 55 of 1,472 studies (3.7%) report all ten basics.

| Field | Reports field (%) | Cumulative (%) |
|---|---|---|
| Latitude / longitude | 70.5 | 70.5 |
| Collection date | 83.4 | 69.7 |
| Target gene | 91.8 | 64.3 |
| Sequencing platform | 96.8 | 64.2 |
| Forward primer sequence | 31.0 | 20.3 |
| Reverse primer sequence | 34.4 | 18.6 |
| Extraction kit | 77.7 | 15.3 |
| Filter pore size (water) | 86.5 | 13.0 |
| Volume / mass extracted | 55.3 | 7.8 |
| Negative controls | 35.2 | 3.7 |

**Next:** re-run with the ENA library_strategy AMPLICON population, from
`data/audits/detail_sources/library_strategy.csv` (cluster job
`cluster/run_detail_sources.sbatch`). That population includes studies
with no paper or a paywalled one, so panel a (all) and panel b (full text)
will differ.

The rough first pass below (39 / 1,437) counted pore size for every study
and used a slightly different population.

Of the 1,437 metabarcoding studies with samples, how many report each of 10
basics needed to repeat the study or reuse its data? The funnel below is
cumulative: each row counts studies that report that field and every
field above it.

| + field | Studies | % |
|---|---|---|
| latitude/longitude | 1,038 | 72.2 |
| collection date | 1,026 | 71.4 |
| target gene | 947 | 65.9 |
| platform | 945 | 65.8 |
| forward primer sequence | 299 | 20.8 |
| reverse primer sequence | 274 | 19.1 |
| extraction kit | 225 | 15.7 |
| filter pore size | 118 | 8.2 |
| volume or mass extracted | 79 | 5.5 |
| negative controls reported | 39 | **2.7** |

- **The finding:** only 39 of 1,437 (2.7%) report all ten.
- **Biggest drop:** primer sequences, from 66% to 21%. Many papers name the
  primer or cite it instead of giving the sequence.
- **Plot:** a funnel, or a horizontal bar per field showing the cumulative
  share. Add a second bar per field for its own (non-cumulative) share, so
  the order chosen does not drive the story.
- **Caveats:**
  - Pore size only applies to filtered water, so split water and sediment.
  - All 1,437 have a full-text paper, because assay_type comes from the
    paper. A version without that condition needs another way to find
    metabarcoding studies (target_gene or library strategy).
- **Cost:** small (minutes). The code is inline in this session; make it
  `scripts/explore/funnel.py`.

**Update 2026-11-30 (user decision): a primer counts as reported if its
name OR its sequence is given** (a named primer can be looked up).
`funnel.py` now reads `pcr_primer_name_forward/_reverse` as well. Result
(paper definition, n = 1,472): forward primer 42.6% (627), reverse 43.0%
(633); cumulative after reverse primer 25.8% (380, was 19%); all ten
reported 78 (5.3%, was 55 / 3.7%). Among these 1,472 full-text studies:
primer sequence 456, name only 171, neither 845.

**ENA-defined funnel (2026-11-30, final population).** Population: studies
with samples and >= 1 ENA run with library_strategy AMPLICON
(`data/audits/detail_sources/library_strategy.csv`); primer = name or
sequence. Figure: `data/snapshots/faire_strict_work/explore/funnel/funnel.{pdf,svg,png,csv}`.

| Field | a: all (n = 1,756) reports / cumulative % | b: full text (n = 1,200) |
|---|---|---|
| Latitude / longitude | 84.2 / 84.2 | 85.6 / 85.6 |
| Collection date | 96.6 / 83.3 | 96.7 / 84.5 |
| Target gene | 60.0 / 50.6 | 87.8 / 74.0 |
| Sequencing platform | 98.3 / 50.6 | 98.0 / 74.0 |
| Forward primer | 27.9 / 22.7 | 40.8 / 33.2 |
| Reverse primer | 27.7 / 20.3 | 40.6 / 29.7 |
| Extraction kit | 51.5 / 16.9 | 74.6 / 24.7 |
| Filter pore size (water; 743 water studies) | 74.3 / 14.3 | 82.7 / 20.9 |
| Volume / mass extracted | 39.2 / 9.3 | 55.2 / 13.6 |
| Negative controls | 26.7 / 4.3 | 35.8 / 6.2 |

All ten: 75 studies (4.3% of a; 6.2% of b).

Caveat before using it in the paper: target gene and primers are 0% in the
556 amplicon studies without full text, because the export fills them only
from paper text (see A2c). The panel-a numbers are a lower bound until the
repository-side mapping is fixed.

Population overlap (studies with samples): ENA AMPLICON 1,726 vs paper
assay_type metabarcoding 1,472; both 1,018; ENA only 708 (no paper 482,
full text 158, paywalled 68); paper only 454 (candidates for the
non-amplicon mislabelling found in A2b).

### A2. Where does each detail live: repository, paper, or both?

For each key field, what share of studies has it only in the BioSample or
ENA record, only in the paper text, or in both? This is the paper's core
argument: without reading the papers, X% of methods would be lost; without
the repository, Y% of sample context would be.

- **Data:** the database. It is not in the export.
  `scripts/explore/detail_sources.py` (cluster:
  `sbatch --account=191001-364393 cluster/run_detail_sources.sbatch`) follows
  every present FAIRe value through standardized_value_evidence to its raw
  facts and their `sources.source_type`. It writes
  `data/audits/detail_sources/value_sources.csv` (study, field, source,
  values) and `library_strategy.csv`. The repository / paper / both
  classification is done locally afterwards.
- **Lead to check:** in studies without deposited data, `instrument` is 0%
  filled even when the paper's full text was read (platform 67%). This
  suggests instrument is only ever mapped from run records, never from the
  paper.
- **Plot:** one stacked bar per field: repository only, paper only, both,
  and neither.
- **Cost:** medium. One script; the cluster run should be fast.

### A2b. Hand check of 20 papers: why values are missing (2026-11-30)

User's bet: many "missing although full text read" cells are our misses,
not the authors'. Checked locally while the detail-sources job ran.

**Sample.** Studies with a local PDF of *their own* paper
(`bibliographicCitation` DOI; data/local_pdfs, auto_fetched_pdfs,
new_pdfs_2026-11-12): 299 study × assay rows, 261 PDFs. Among those that
are metabarcoding with deposited samples, 78 have no forward primer
sequence and 32 have one. 20 distinct papers drawn at random (seed
20261130) from the 78. List: `reference/gap_check/studies_2026-11-30.csv`.

**Method.** For each PDF, the project's own extractor
(`extraction/pdf.py`): `extract_pdf_text` (whole paper) and
`extract_pdf_sections` (the Methods-like sections, capped at 40,000
characters, that are sent to the model). Regex search of both for primer
sequences, primer names, control wording and instrument names; then the
snippets were read by hand and compared with the export
(projectMetadata and extras_projectMetadata).

Pitfall found on the way: `associated_resource` holds the paper's whole
reference list (top DOIs: SILVA 352 studies, DADA2 293, QIIME 223, ...),
so matching PDFs on it picks cited methods papers. Use
`bibliographicCitation` for the study's own paper.

**Forward primer, per paper (20):**

| Why it is missing | Papers | Studies (last 6 chars) |
|---|---|---|
| Not an amplicon study, mislabelled metabarcoding (species descriptions, ribo-tag metatranscriptome) | 4 | 02eab5, 77de6d, e08a07, 2eecc4 |
| Primer *names* extracted, sequence not printed and not looked up (515F/806R, 519F/802R, Uni519F/806r, BTH-1F/R) | 4 | 95f010, 5ce328, 11142a, aa7395 |
| Primer names in the sent Methods text, **not extracted** (341F/805R, 341F/806R, 515F/806R, 9F/541R, 23F/958R, ss5Z/ITSintfor2; 518F found but 926R missed; 515f/806r stored as the name "archaeal") | 8 | e5c5f9, fbe6b7, c67017, 6250c0, 02dda9, 22dd31, 0de8f0, 6a10af |
| Primer **sequences printed** in the sent text, not extracted (PDF glyph damage: `5 0-`, `/H11032`, sequences split by spaces) | 3 | fa115f, f4ce6c, 51fed2 |
| Methods paragraph never sent to the model (section splitter sent Results text instead; 37,886 of 40,000 chars) | 1 | d7cf3f |

So 16 of 20 papers do report their primers in some form; 0 of 20 got a
sequence. Only 4 are genuinely silent (and those are not amplicon studies).

**Other fields in the same 20 papers:**
- **Negative controls:** d7cf3f says "PCR-negative controls were included"
  in the paragraph that was never sent (export: missing). fa115f exported
  as 0 with nonsense evidence ("As a quality control step, 476 B.").
  e08a07 exported as 1 from "Growth was determined against a distilled
  water blank" (a culture assay, false positive).
- **Instrument:** 11142a states "Illumina MiSeq platform" in the sent
  Methods; export blank. Supports the instrument lead above.
- **Target gene:** d7cf3f (V1V2, V9, COI) exported empty.
- **Assay type:** 22dd31 (9F/541R amplicons on 454) exported as
  "other: metagenomics"; 4 non-amplicon papers labelled metabarcoding.
- **Section splitter:** one PDF (10.1111/j.1755-0998.2011.03081.x, from
  the first, wrongly matched draw) yields 0 characters of sections from
  20,450 characters of text, so nothing would be sent.

**Not yet known: which step dropped them.** The export cannot tell
"model never extracted it" from "extracted, then mapping or validation
rejected it" (e.g. a sequence with spaces failing the IUPAC check, or a
name not resolved to a sequence). `scripts/explore/gap_raw_facts.py`
(cluster: `sbatch --account=191001-364393 cluster/run_gap_raw_facts.sbatch`,
read-only) dumps these 20 studies' sources, method raw facts and FAIRe
values with their evidence to `data/audits/gap_check/`.

**Candidate fixes (need user approval before touching the DB):**
1. Primer lookup table: resolve common primer names (515F Parada, 806R
   Apprill, 341F, 805R, 785R, 27F, 1492R, 519F, 802R, 926R, Euk1391f,
   EukBr, MiFish-U, mlCOIintF, ...) to sequences, marked as inferred from
   the name. Would fill 4/20 here directly and 8/20 once names are
   extracted.
2. Normalize PDF glyph damage before validation: strip spaces inside
   IUPAC runs, map `5 0-`, `5′-`, `/H11032` etc.
3. Section selection: always include paragraphs that mention PCR /
   primer / amplif / sequenc, even when the heading splitter fails, and do
   not spend the 40,000-character budget on Results.
4. Assay type: a non-amplicon guard (species descriptions in IJSEM,
   culture work) before labelling metabarcoding.

### A2c. Which source fills which field (2026-11-30)

From `data/audits/detail_sources/value_sources.csv` (study x field x
source type, present FAIRe values only; counts are study x field x source
rows):

| Field | article_fulltext | repository_api |
|---|---|---|
| target_gene | 3,741 | 0 |
| pcr_primer_forward | 1,034 | 0 |
| pcr_primer_name_forward | 577 | 0 |
| neg_cont_0_1 | 5,017 | 129 |
| platform | 3,768 | 3,560 |
| instrument | 0 | 3,560 |

So target gene and primers are never taken from repository records, and
instrument is never taken from papers. ENA runs carry `target_gene` (the
seed-discovery client already reads it:
`seed_discovery/clients/ena_portal.py`) and MIMARKS BioSamples often carry
target_gene / target_subfragment / pcr_primers. Mapping gaps, not author
silence.

Next: `scripts/explore/repo_fact_types.py` (cluster:
`sbatch --account=191001-364393 cluster/run_repo_fact_types.sbatch`,
read-only, one full scan of raw_facts) lists every source type x fact type
x raw field with counts, to see which repository fields are stored as raw
facts but never mapped, and which are not fetched at all.

### A2d. Non-LLM fixes from the 20-paper check (2026-11-30)

Raw facts of the 20 studies (`data/audits/gap_check/`, cluster job
`run_gap_raw_facts.sbatch`) showed that primer names and sequences come
from the deterministic regex step (`deterministic_text_search_flagging`,
`extraction/search_flags.py`), not the LLM, so most primer misses were
code bugs. Fixed, tested on the 20 real PDFs, committed and pushed:

| Commit | Fix | Effect on the 20 papers / export |
|---|---|---|
| 8453db6 | Primer names: "X and Y primers", "primers X (...) and Y", "NAME forward/reverse primer" anywhere in the sentence; names need a digit or two capitals (no "archaeal"); PDF glyph repair (`5 0-`, `/H11032` -> 5'/3'); a printed sequence goes to the primer named next to it; only the amplification pair's sequences; labelled adaptor/key sequences skipped | names found in 16 papers (was 7); sequences in 4, none wrong (was 2 papers with wrong reverse sequences: 454 adaptors, sequencing primers) |
| ca604cc | BioSample `pcr primers`, `pcr_primers`, `target gene`, `target_gene`, `taxonomic identity marker`, `target subfragment` mapped (were only in source_unmapped); parser for 713 distinct real `pcr primers` formats | export: pcr primers 74 studies, target gene 96, target subfragment 53; parser gives both sequences for ~200 of 713 values, the rest are mostly sample codes ("V4V37") or sizes |
| 8b16aab | Primer references from PDF text: sentence windows (were whole pages), citation within 200 characters of the name (fallback: 80 after "primer"), cited author must be the reference's first author, Vancouver-style references split | wrong references (Geneious, sklearn, BLAST, CAP3, page headers) gone; correct ones (Muyzer, Weisburg, DeLong, Chun) kept |
| 3f4b9c9 | assay_type regex: weak cues ("universal primers", "multiple taxa", "biodiversity assessment") need community sequencing evidence and no "sp. nov."/"type strain" | 3 species-description papers no longer metabarcoding from the regex (the LLM still says so for 1, e08a07) |
| 8560ebf | PDF sections: with no Methods heading detected, primer/PCR/control sentences from unsent non-Results sections are recovered and sent first (max 12,000 characters) | mec.15698 PCR-negative-controls paragraph now reaches the model. Across all 940 readable local PDFs the fallback fires for 192 (20%); 107 of those sent no section at all before |
| 298d15c | instrument from the paper fact `sequencing_platform` (already mapped to platform), only recognised HTS models, written as ENA instrument_model names | instrument had 0 paper values in the export |

Tests: new `tests/unit/test_primer_detection_real_papers.py`,
`tests/unit/test_mapping_mimarks_primers.py`, two new tests in
`test_extraction_publication_metadata.py`. Full unit suite: 1,495 pass;
3 failures (`test_extraction_faire_fields` x2, `test_llm_benchmark` x1)
fail before these changes too; `test_taxonomic_assay` ordering tests are
flaky (pass/fail between identical runs) before and after.

**What each fix needs to take effect:**
- Mapping only (remap + export, no extraction): ca604cc (BioSample
  attributes), 298d15c (paper instrument).
- Deterministic extraction rerun (no LLM): 8453db6, 8b16aab, 3f4b9c9.
  These run inside EXTRACT_TEXT_FACTS together with the LLM calls, so they
  need a separate "deterministic only" pass over the stored full texts
  that replaces the old `deterministic_text_search_flagging` and
  `primer_reference_citation` facts. Not written yet; touches the DB, so
  it needs the user's approval.
- 8560ebf changes only what the LLM sees: takes effect when the LLM
  extraction is rerun (planned Sonnet pass, A2e).

**Still LLM misses (for the Sonnet pass, not fixed here):**
negative controls judged wrongly (fa115f "0" from "As a quality control
step, 476 B."; e08a07 "1" from a culture-assay "distilled water blank";
d7cf3f "0" because its paragraph was not sent), target_subfragment junk
("7.4-Forw", "ITS reverse", "10-30"), assay_type metabarcoding for a
1993 species description (e08a07), names like "ss5Z", "ITSintfor2",
"7.4-Forw" (no F/R form) not found by the regex.

### A2e. LLM + regex rerun with Codex (plan, 2026-11-30)

User decision: rerun the paper extraction (LLM and regex) before the next
remap, with Codex first and the Claude API for whatever remains.

**Structure (scripts/llm_rerun/):**
1. `make_study_list.py` (local) -> `reference/llm_rerun/studies_2026-11-30.csv`:
   the 3,625 export studies with full text, priority 1 = amplicon with
   data (1,632), 2 = other with data (734), 3 = no deposited data (1,259).
2. `build_bundle.py` (cluster, `cluster/run_llm_rerun_bundle.sbatch`,
   read-only, offline): one `papers/<paper_id>.md` per paper (studies
   sharing a DOI share a file) with the text the fixed extractors select
   (local PDF first, else cached Europe PMC XML; section recovery A2d),
   the abstract and the new regex results as hints; `manifest.csv`;
   `regex_facts.jsonl` = new deterministic facts per study (the regex half
   of the rerun); `skipped.csv`. Packed to
   `data/llm_rerun_2026-11-30.tar.gz` (text only, no PDFs needed on the
   laptop).
3. Codex works in the unpacked folder: `AGENTS.md` (instructions, read by
   Codex automatically), `example_result.json`, `validate_result.py`
   (standard library only). Output `results/<paper_id>.json`: study_kind,
   one entry per sequenced marker (gene, region, primer names/sequences/
   references, amplicon size, annealing temperature, cycles) and 17 method
   fields; every value carries a verbatim quote that the validator finds
   in the paper file; "not reported" is null, never 0.
4. Loader (not written yet; needs approval, runs on the cluster under the
   usual writer-job guard): validated results -> raw_facts with their own
   extraction_method, old LLM and regex facts for the same fields marked
   rejected (kept, so it can be rolled back); regex_facts.jsonl replaces
   the old deterministic facts. Then remap + export.

**Why Codex should not edit the database directly:** the database is on
the cluster (Codex runs on the laptop); other jobs read and write it;
values written by hand bypass provenance (source, quote, method) and the
validator; and a file per paper can be checked, redone, compared with a
second model and rolled back.

Pilot: a hand-written result for 10.1007/s00227-023-04235-y validates;
the validator rejects invented quotes, bad sequences, missing keys and
non-0/1 control values.

**Bundle (2026-12-01).** 3,600 paper files (2,805 local PDF, 795 Europe
PMC XML; priority 1: 1,630, priority 2: 733, priority 3: 1,237); 25
studies skipped (24 no PDF and no PMCID, 1 no sections). Median 12,919
characters per file, 53.8 MB in total (about 13M tokens). Unpacked at
data/llm_rerun_2026-11-30/ (git-ignored: paywalled full text). Messages:
review_notes.md (reviewer → Codex, read each session) and codex_log.md
(Codex → reviewer).

**Codex pilot (2026-12-01): 18 of the 20 hand-checked papers** (one has no
text in the bundle, one is the worked example). All 18 validate.

| Hand-check finding (A2b) | Codex pilot |
|---|---|
| 4 non-amplicon papers labelled metabarcoding | 4/4 caught: 3 isolate_or_culture (02eab5, 77de6d, e08a07), 1 metatranscriptome (2eecc4) |
| Primer names in Methods, not extracted (6 in bundle) | 341F/806R, 515F/806R, 23F/958R + nested 334F/915R, 9F/541R, 518F/926R found; 6250c0 classed "other" (Symbiodinium genotyping by Sanger, defensible) |
| Sequences printed, not extracted | fa115f: Euk1391f/EukBr and LR0R/LR2 sequences extracted. 51fed2: hand check was wrong, the printed sequences are 454 adaptors and LSU1 is only in Table S1. f4ce6c: an isolate study (Mn-oxidizing isolates), not amplicon |
| d7cf3f Methods never sent | now sent: neg_cont 1 ("PCR negative control"), COI + 18S V1-V2 + V9, MiSeq v3 |
| e08a07 false neg_cont 1 (culture water blank) | null |
| fa115f neg_cont 0 with nonsense evidence | null |
| 11142a instrument blank | HiSeq 4000 (shotgun); the 515F/806R MiSeq amplicon was dropped because assays were only allowed for amplicon papers (rule changed) |

Rule changes after the pilot (AGENTS.md, validator): amplicon assays are
listed whatever the main study_kind (empty only for isolate/qPCR);
samp_store_sol excludes liquid nitrogen / dry ice; extraction kit excludes
clean-up kits; a set-only primer name goes in both directions; several
instruments joined with " | ". 232 paper files had NUL glyphs (grep sees
them as binary): replaced by U+FFFD in the bundle and in build_bundle.py;
the validator maps NUL to U+FFFD so old quotes still match. Six pilot
results are to be redone, then 30 papers in manifest order.

**Codex batch 2 (2026-12-01): 30 papers in manifest order + 6 redone.**
The six redone pilot results follow the new rules (watres: 515F/806R
assay, "Illumina HiSeq 4000 | Illumina MiSeq"; storage solutions and
the CleanAll kit cleared; LSU1 for both directions; mec_15698 primers
stay null, Table S2 only).
- study_kind: 28 amplicon, 2 other (both computational protocol papers:
  mOTUs, EasyAmplicon). Correct.
- Primer names in 25 of 28 amplicon papers; sequences in 15. The three
  without names refer to absent supplementary tables (edn3_8: four
  assays) or report only "Leray" (ece3_11631). Regex hints with Illumina
  adapter tails (ece3_10099) were trimmed to the primer correctly.
- Fill among the 30 (non-null): otu_seq_comp_appr 27, platform 27,
  instrument 26, otu_db 23, samp_store_temp 21, nucl_acid_ext_kit 20,
  neg_cont 19, samp_store_dur 19, samp_vol_we_dna_ext 18,
  samp_collect_device 17, seq_kit 15, lysis 13, size_frac 13,
  samp_store_sol 10, filter_material 7, pos_cont 4.
- **Error found: shifted fields** in 2 of 30 (ece3_4213, edn3_70014):
  from nucl_acid_ext_lysis on, each value sits one key early (platform in
  lysis, instrument in platform, kit in instrument, clustering in
  seq_kit, database in otu_seq_comp_appr). Quotes were valid, so the old
  validator passed them. Validator now checks field content (platform
  technology only; instrument not a kit; seq_kit not clustering; lysis not
  a platform; otu_seq_comp_appr names a method) and catches both; Codex
  redoes them.
- Cosmetic: Unicode hyphens and PDF-split names ("27 F", "S -DBact") in
  primer names; fixed in place by the reviewer in 10 results (values only,
  quotes untouched) and now rejected by the validator.
- Open, minor: ece3_10869 reports "V3-V4" with 27F/1492R on PacBio (the
  paper says so; full-length primers). "Leray" used as subfragment and as
  a set-only primer name.

Next: 2 fixes, then 50 papers in manifest order.

**Codex batch 3 (2026-12-01): 2 fixes + 50 papers; 98 of 98 valid.**
- study_kind: 41 amplicon, 5 isolate_or_culture, 2 unclear (files with
  only data-availability text, or sampling without sequencing methods),
  1 shotgun_metagenome, 1 other (PETase biochemistry). All plausible.
- `scripts/llm_rerun/audit_results.py BUNDLE [ids]` checks that every
  primer sequence occurs in its own quote, that every number occurs in its
  quote, lists controls coded 0, and lists regex-hint names/sequences
  the result does not use. Batch 3: no sequence outside its quote. Numbers
  not literally quoted were sums of two-phase programmes (16+25 = 41,
  5+18 = 23) and one "5 5° C" PDF split. Unused hints were qPCR, DGGE,
  clone-library, isolate or blocking-oligo primers, each explained in the
  result notes. One real slip: 10_1002_lom3_10590 took 52 C / 35 cycles
  from the first-round 27F/1492R PCR for its 341F/785R entry (rule
  clarified in AGENTS.md; left as is).
- Independent check: Codex redid the worked-example paper
  (10_1007_s00227_023_04235_y) without copying example_result.json: same
  primers and kits, plus RNAlater and storage durations the example missed.

**Unattended run (started 2026-12-01 10:52).** The VS Code extension ships a
signed-in Codex CLI. `scripts/llm_rerun/run_codex_batches.py BUNDLE --batch
50 --workers 2` splits the 3,502 remaining papers into 71 queue files and
runs `codex exec` sessions (workspace-write sandbox) two at a time; each
queue is validated after its session and retried once. It stops when all
papers are valid, after two weak sessions in a row (fewer than 5 new valid
results: usage limit or error), or when BUNDLE/STOP exists. Progress in
BUNDLE/run_log.txt.

**Usage limit and token savings (2026-12-01).** The first unattended run
did 2 queues of 50 (8-9 min each, all valid; audit: one spaced-sequence
miss, one sequence quoted from an unrelated sentence) and then hit the
Codex usage limit at 11:02 with 201 papers done. Changes:
- Runner waits out the limit (parses "try again at", probes every 15 min)
  instead of stopping.
- Validator: a primer sequence must be printed in its own quote. AGENTS.md:
  every regex-hint sequence goes into assays or is explained in notes.
- `trim_bundle.py` on papers without a valid result: drops statistics,
  data availability, supplement, acknowledgement, phylogeny, taxonomic
  description and intro/results/discussion sections (unless the title
  names sequencing, sampling, DNA or PCR work) and caps abstracts at 1,500
  characters: 50.8 MB -> 44.6 MB. Intro/results/discussion were already
  under 1% of the bundle (the section selector keeps Methods). Untrimmed
  copy: data/llm_rerun_2026-11-30_papers_untrimmed/.
- Sessions of 10 papers (context, and so input tokens, grow with every
  paper in a session) and low reasoning effort (`--effort low`).

Low-effort audit, first 6 queues (60 papers, 11:12-11:28, 4-6 min per
10-paper session): 60/60 valid; 46 amplicon, 9 shotgun, 2 isolate, 2
other (a meta-analysis, a CRISPR-locus amplicon study), 1
metatranscriptome. No sequence outside its quote; numbers not literally
quoted are sums of two-phase programmes. Every unused hint primer is
explained in notes (T-RFLP, isolates, cDNA synthesis, positive-control
primers, Illumina index adapters). 10_1016_j_isci_2023_108588 records
jgHCO2198 as forward and mlCOIintF-XT as reverse because the paper labels
them so (an author error; candidate for a direction check in the loader).
Quality matches medium effort.

**Claude API run (2026-12-01 afternoon).** User approved up to $50
(prepaid $60, no refill) and sending paper text to Anthropic.
`scripts/llm_rerun/claude_batch.py`: Sonnet 5.5 (`claude-sonnet-5-5`),
Message Batches, thinking off (`between_tools`), effort medium, AGENTS.md
rules + worked example as a cached system prompt, one paper per request,
same validator; budget guard on every submit (ledger
`claude_ledger.json`). Codex runner stopped at 558 Codex results so
the two do not duplicate.
- Pilot, 50 papers Codex had done (19 from the hand check): $0.73. 45
  comparable: primer names agree 29 / 31 papers, primer sequences 18 / 18,
  target gene 30 / 33; negative controls same in 45 / 45. study_kind
  differs in 8, mostly mixed shotgun + amplicon papers (Codex
  "shotgun_metagenome", Claude "amplicon"; assays recorded either way).
  Value differences are wording ("DNeasy PowerSoil Kit (QIAGEN)" vs
  "DNeasy PowerSoil extraction kit (QIAGEN)"), not errors.
- First 500 (manifest end): $6.35, 1.27 cents per paper; 388 valid at
  first. Failures were mostly quotes Claude had cleaned: manuscript line
  numbers inside sentences, "###" headings, spacing ("0.45μm" vs
  "0.45 μm", "a n d t h e"), and DGGE / clone / assembly methods put in
  otu_seq_comp_appr. Validator now matches quotes in three tiers
  (exact; ignoring heading marks and bare 1-4 digit tokens; ignoring
  whitespace and hyphens) and rejects "..." inside quotes; AGENTS.md:
  otu_seq_comp_appr only for OTU / ASV methods, no "...", only listed
  keys. Revalidation of stored replies (no cost) recovered 46; 70 retried
  with their errors ($2.07 est.).
- Remaining 2,542 papers submitted in one batch, estimate $37.62
  (measured cost per paper + 15%); projected total $46.77.

**Rerun finished (2026-12-01 evening).** 3,573 of 3,600 papers have a
valid result (558 Codex, 3,015 Claude); 27 have none (failed validation
twice; 6 priority 1, 6 priority 2, 15 priority 3; list in
`missing_after_claude.txt` in the bundle). Claude spend $40.49 (pilot
$0.73, first passes $36.28, retries $3.48). Main batch: 2,384 / 2,542
valid at first; retries recovered 62 / 70 and 139 / 158.

study_kind over all 3,573: amplicon 2,240; shotgun metagenome 556;
isolate or culture 385; other 238; metatranscriptome 112; qPCR / ddPCR
29; unclear 13. `audit_results.py`: no primer sequence outside its own
quote (now enforced by the validator); 147 numbers not literally in
their quote (sums of two-phase PCR programmes, PDF-split numbers); 15
controls coded "0" (paper says none used); unused regex hints (541 names,
463 sequences) are the qPCR / isolate / clone / adapter primers the
results explain in notes.

**Loader and remap (built 2026-12-01; user approved overwriting the old
paper values, keeping fields the rerun did not cover).**
`scripts/llm_rerun/load_results.py` (tests:
`tests/unit/test_llm_rerun_loader.py`), cluster job
`cluster/run_load_rerun.sbatch` (dry run by default; `LOAD_APPLY=1` backs
up the database, loads, then re-maps the loaded studies and the studies
sharing samples with them via `remap_all.py --studies`).
- Retired (review_status = rejected, reversible): old paper-text and
  supplement facts (LLM, judged search, section-category, regex, primer
  citations, primer-library inherited sequences) whose mapping targets any
  of the 28 covered FAIRe fields + assay_type; all old regex facts.
  Repository facts and paper facts for other fields stay. Needed because
  mapping keeps the oldest fact per field.
- Added: one fact per non-null result value, extraction_method
  `llm_rerun_2026_12`, quote as evidence, model in confidence_metadata;
  `study_kind` as its own fact (for the funnel population); assay_type
  metabarcoding / targeted / "other: ..." from study_kind. Papers with
  several assays get one ASSAY entity each (one projectMetadata row per
  assay); single-assay papers stay study-level. New regex facts are added
  only for fields the LLM result does not cover.
- Every result value passes its mapping transform (checked on all 3,573
  results, 0 dropped). `neg_cont_type` has no FAIRe target and is stored
  only.

**Mapping speed fix (619542c).** Same pattern as the export bug
(029003d): per-sample / per-run queries that SQLite can answer from a
study-wide index. Now one query per study for the leftover-attribute
pass, the sample-type lookup, the materialSampleID lookup and the
experiment-run materialisation. Not yet timed on the cluster database.

**Load run, job 90432 (2026-12-01/02).**
- Dry run: 6,387 s. Load: 7,231 s. All 3,573 studies were loaded:
  48,632 old LLM/text facts and 24,960 old regex facts retired,
  52,653 new LLM facts and 5,098 new regex facts added.
- Backup: `fair_ocean.db.bak-pre-llm-rerun-20261201`.
- Remap: 3,790 studies queued (3,573 loaded, plus those linked through
  shared samples, in 3,335 components). Queueing took 777 s.
- **Still too slow.** 550 studies mapped in 11.0 h, at a mean of 72 s and
  a median of 18 s per study.
  - Percentiles: p90 139 s, p99 1,080 s.
  - Small studies (<100 values) still took a median of 7 s, mean 21 s.
  - The ten largest took 12–41 min each, at about 63 values/s; for
    example STUDY-19dd2727d4f7 has 147,797 values and took 2,353 s.
  - At this rate the 3,240 left need about 65 h, more than the 48 h
    limit.

**Speed fix 2 (2026-12-02).** Three causes:
1. **Primer lookup.** `resolve_primer_sequences_from_corpus` ran a
   corpus-wide self-join on raw_facts (name facts × sequence facts) once
   or twice per study. SQLite drives the join through the study_id
   index, so big studies are scanned in full. This is a fixed cost on
   every study.
   - Fix: with `FAIR_OCEAN_PRIMER_CORPUS_CACHE=1`, the library is built
     once per process with two plain queries. A unit test checks that it
     gives the same answers as the join.
2. **SQLite page cache.** It was left at the 2 MB default in the remap
   jobs. `FAIR_OCEAN_SQLITE_CACHE_MB` existed but was only set for the
   export. It is now 16 GB in run_load_rerun and run_remap, with the job
   memory raised to 64G.
3. **A flush per new value.** mapping/faire.py flushed after every new
   StandardizedValue only to get its id. The id is now set when the value
   is created, and the 15 per-value flushes are gone, so inserts go in
   batches.

Restart: the job releases the claim left by the cancelled run, then
continues. The loader skips studies that are already loaded, and the
backup is not repeated.

**Restart, job of 2026-12-02 09:28, plus profile job 92745.**
- The restart spent about 2 h on the dry run, load and queueing again
  before mapping. RESUME=1 now skips all three.
- It also made a second backup by mistake. The job now backs up only if no
  `bak-pre-llm-rerun-*` file exists yet.
- Mapping was slower than before: STUDY-24f54e374927 (96 values) took
  18 min.
- The profile, run on the 20261202 backup copy, gave 917 s in total.
  Of that:
  - 849 s went to `_sample_types_for_entities`, the batched query from
    619542c. With `fact_type_candidate IN (...)`, SQLite used the
    fact_type_candidate index and read that attribute for every sample in
    the database.
  - 63 s went to `_alias_candidates`, which loaded every
    SAME_PHYSICAL_SAMPLE_AS link in the database on every study.
- **Speed fix 3:** both queries now read only this study's samples, with
  `+ ""` keeping SQLite on the entity indexes. Checked with EXPLAIN QUERY
  PLAN: raw_facts by ix_raw_facts_entity_id, entity_relationships by
  from_entity_id.
- Profile after fix 3: STUDY-24f54e374927 took 16 s, down from 917 s.

**Speed fix 4 (2026-12-02).**
- STUDY-24f090471a33 ran for 6+ h in the remap. Stack dumps from the
  profiler, every 10 min, all stopped at
  `materialize_legacy_experiment_runs`, in the duplicate check for each
  copied run fact. That check filters on entity_id, source_id,
  fact_type_candidate, raw_value and source_locator, and SQLite can
  answer it from the source_id or fact_type_candidate index, i.e. a
  corpus-wide scan per fact.
- Fix: the experiment's facts are read once by entity_id and checked in
  memory.
- Queue: `scripts/order_map_queue.py`. In RESUME mode the queue is
  ordered by linked sample count, smallest first; stuck studies are
  parked (manual review); a study over 1 h (TASK_LIMIT) is parked; and
  UNPARK=1 puts parked studies back in the queue.
- Since 9ddc49e (2026-12-02) TASK_LIMIT defaults to 0 (no limit), and
  UNPARK also puts back a study left claimed/running by a cancel.

**Remap finished (2026-12-04 04:19 CST).**
- The final RESUME=1 UNPARK=1 run processed 828 MAP_FAIRE tasks:
  828 completed, 0 failed, 0 deferred. Afterwards 0 MAP_FAIRE tasks
  were queued and 0 parked.
- The largest study was STUDY-24f090471a33, with 1,025,730 FAIRe
  standardized values. It completed at 03:41.
- Whole task table after the run (all task types): pending 715,207,
  completed 258,598, retry_pending 6, manual_review_required 1,645,
  cancelled 17,700, claimed/running/failed 0. None of the pending
  tasks are MAP_FAIRE.
- Why the remap is sample-heavy: paper facts are study-level, but
  STUDY-level MappingRules that target sampleMetadata (filter_material,
  size_frac, samp_vol_we_dna_ext, samp_store_*, samp_collect_device,
  ...; mapping/rules.py) broadcast to every sample row. So a paper
  rerun changes sample-level values too, and skipping sample-level
  mapping would drop them.
- Next: sharded export, then correct_to_faire.py, then redo the
  figures.

**Export after the rerun: faire_2026-12-04 (merge job 92812, 2026-12-04
09:20 CST).** Local copy: `data/snapshots/faire_2026-12-04_strict`.
All figures are redrawn into the top-level `figures/` folder.

Totals, 11-30 → 12-04. Both are counted the same way here: a shared
sample counts for every study it lists, and project_id is any value.
This is why the "in N studies" numbers differ from the earlier summary
(4,883 / 3,291 / 3,769 / 2,262), which used another definition.

| Count | 11-30 | 12-04 |
|---|---|---|
| Studies (projectMetadata) | 7,102 | 6,880 |
| projectMetadata rows (study x assay) | 7,546 | 7,747 |
| Samples | 439,045 in 4,935 studies | 439,045 in 4,935 studies |
| Libraries | 386,851 in 3,350 studies | 386,851 in 3,350 studies |
| Distinct project_id values | 5,843 | 5,622 |
| PRJ* BioProject accessions | 3,758 | 3,755 |
| Studies with neither samples nor runs | 2,167 | 1,945 |
| Study access (all 10,100 DB studies) | 5,165 full text / 1,131 paywalled / 3,804 no paper | same |

**222 studies left the export (open).**
- All 222 are full-text papers that were in the rerun (220 from the
  seed DOI list, 2 from Qiita). All had no samples or runs.
- The LLM classed them as amplicon (221) or metatranscriptome (1).
  None were flagged not marine on 2026-12-01 (189 relevant,
  33 unknown).
- None appear on any sample or run row of the new export.
- So the export skipped them either because nothing was mapped (no
  project_id and no study-wide value) or because they now link to
  other studies' samples without homing any.
- Read-only check: `scripts/explore/why_dropped.py DB
  cluster/dropped_studies_2026-12-04.csv OUT`, with 30 kept rerun
  studies as controls.
- They also explain most of the projectMetadata drops below.

**Fill, % present: 11-30 → 12-04** (projectMetadata denominators
7,546 → 7,747; samples 439,045 both times).
- Gains:
  - pcr_primer_name_forward 7.3 → 28.9, reverse 5.4 → 28.7;
  - pcr_primer_forward 11.5 → 19.0, reverse 12.5 → 18.8;
  - instrument 49.0 → 67.4;
  - seq_kit 7.9 → 16.6;
  - assay_type 43.8 → 48.4;
  - platform 64.9 → 68.2;
  - samples: samp_collect_device 23.5 → 34.2, filter_material
    6.4 → 14.6, samp_vol_we_dna_ext_unit 24.5 → 34.8.
- Drops:
  - pcr_primer_reference_forward/reverse 34.1 → 16.5;
  - pos_cont_0_1 18.2 → 5.0;
  - pcr_0_1 46.9 → 35.6;
  - neg_cont_0_1 24.3 → 14.6;
  - nucl_acid_ext_lysis 25.8 → 16.2 (samples);
  - ampliconSize 13.9 → 7.5;
  - target_gene 41.4 → 35.2;
  - samp_store_sol 17.2 → 12.0;
  - annealingTemp 20.8 → 16.0;
  - pcr_cycles 21.3 → 16.6;
  - otu_db 37.7 → 33.9.
- Why the drops: the 222 lost studies, the extra assay rows, and the
  rerun's quote requirement. The new extraction gives a value only
  with a supporting quote, so the old 0/1 defaults and loose primer
  citations are gone.
- Unchanged: decimalLatitude 68.8; nucl_acid_ext_kit 42.8 → 43.8;
  size_frac 23.6 → 24.4.

**Funnel (ENA AMPLICON population, same n), all ten basics reported:**
- a (n = 1,756): 4.3% → 9.1% (75 → 160 studies).
- b (n = 1,200, full text): 6.2% → 13.3%.

Per field, reports % (b):
- forward primer 40.8 → 76.6, reverse 40.6 → 76.1;
- extraction kit 74.6 → 73.2;
- pore size 82.7 → 86.2;
- volume 55.2 → 57.6;
- negative controls 35.8 → 30.1;
- target gene 87.8 → 87.5.

The primer jump drives the doubling. Cumulative after both primers
(b): 29.7 → 63.8.

**Overview figure:** unchanged. Samples did not change (15,735
locations, 301,362 samples with coordinates, 2,789 home studies).

**New figure: where the studies came from**
(`figures/study_sources.{pdf,svg,png,csv}`, made by
`scripts/explore/plot_sources.py data/audits/source_counts/study_sources.csv STRICT_DIR figures`).
Each study is counted once, under its single source or under
"Several sources".
- a: studies per source, split into in export / flagged not marine /
  merged into another study / not exported for another reason.
- b: samples in the export.

| Source | Studies | In export | Not marine | Merged | Other | Samples |
|---|---|---|---|---|---|---|
| Seed DOI list | 3,149 | 2,357 | 19 | 0 | 773 | 119,773 |
| ENA | 1,337 | 1,314 | 1 | 0 | 22 | 82,876 |
| MGnify | 207 | 140 | 62 | 0 | 5 | 9,639 |
| JGI GOLD | 1,859 | 1,130 | 704 | 0 | 25 | 137,345 |
| Qiita | 181 | 77 | 97 | 0 | 7 | 23,060 |
| CNCB GSA | 2,536 | 1,585 | 951 | 0 | 0 | 33,129 |
| MG-RAST | 0 | 0 | 0 | 0 | 0 | 0 |
| Citing papers | 143 | 133 | 0 | 7 | 3 | 354 |
| Small hand lists | 1 | 1 | 0 | 0 | 0 | 622 |
| Several sources | 112 | 104 | 6 | 0 | 2 | 31,943 |
| No seed row | 575 | 39 | 0 | 527 | 9 | 304 |
| Total | 10,100 | 6,880 | 1,840 | 534 | 846 | 439,045 |

The source and status columns are from the 2026-12-01 database
(study_sources.csv); "in export" is from the 12-04 export.
"Not marine" counts only studies that are neither exported nor merged.

**MG-RAST check (2026-12-04, scripts/explore/mgrast_check.py, cluster output
`data/audits/mgrast_check.csv`).** 780 MG-RAST paper seeds, 23,059 MG-RAST
samples scraped for them.
| Seed | Not in main DB | In main DB |
|---|---|---|
| Skipped by mgrast_seeds_to_csv (no DOI, PMID or paper title) | 750 | 0 |
| Written to the seed CSV | 27 | 3 |
- No main-DB study carries an MG-RAST project id; the 3 matches are by
  BioProject or DOI, under other sources.
- 23,042 of the 23,059 samples belong to seeds not in the main DB.
- So the 0 in the source table is real: 750 seeds were never written for
  lack of a paper, and the 27 written ones were not ingested (reason open).
- Scope kept as is (user, 2026-12-04): marine + freshwater only, no soil.

**Fixed re-export (faire_2026-12-04, TABLES=projectMetadata, back 2026-12-04).**
7,605 studies, 9,234 project rows (first 12-04 export: 6,880 / 7,747;
11-30: 7,102). The fix brought back the 222 plus 503 more. All 503 are
full-text papers (485 DOI list, 4 GOLD, 2 Qiita, 12 no source) that the
same assay-link rule had already been skipping before the rerun; none were
in the 11-30 export. 414 are relevance "relevant", 89 "unknown". No study
left the export. 7,605 + 2,495 not exported = 10,100.

**Not exported (data/audits/not_exported.csv), 2,495 studies:** not_marine
1,840, merged 522, analysis_only 124, other 9 (empty records: no samples,
links or values). All 1,840 not_marine carry the curation reason
study_not_marine. Title screen: 9 have aquatic titles and look like
freshwater or coastal misflags (anchialine cave sediments, Sonneratia
mangrove sediment, six-lake sediment, aquatic-plant sediment, Poyang Lake
microplastics, Guadeloupe freshwater mosquito sites with 894 samples,
UK river/effluent): STUDY-9be2d70a0453, -5420253d9691, -43f88d9efb40,
-8bdd4c79611a, -1fe9c32039b3, -6c046c7c6d7a, -1198aecdedaa,
-471f11fa38aa, -2967bfe91f86. The rest (zebrafish, soil, gut, sludge) are
correctly out.

**MG-RAST environments (title screen of the 780 seeds, 23,059 samples).**
Mostly not marine: host/human 79 seeds (7,744 samples), soil/plant 86
(2,790), engineered 46 (420), freshwater 26 (1,901), marine 68 (1,699),
unclear 475 (8,505). The MG-RAST seed "marine" tag is loose. Adding it
would bring roughly 100-150 marine/freshwater projects and 3-5k samples,
almost all without a paper. Low priority.

**ENA seeds (scripts/explore/ena_check.py, data/audits/ena_check.csv).**
14,546 seed studies, all ENA marine-tagged (high confidence), 493,372
samples, 624,866 runs. Matched to the fixed 12-04 strict export by run
accession (377,510 in the export) or BioProject/ERP (3,780). Kind from the
seed runs: community = METAGENOMIC/METATRANSCRIPTOMIC source or AMPLICON.
| Kind | Status | Paper | Studies | Samples | Runs |
|---|---|---|---|---|---|
| community | in export | no paper | 2,331 | 78,399 | 114,486 |
| community | in export | paper | 444 | 45,683 | 60,407 |
| community | not in export | no paper | 7,797 | 245,931 | 303,634 |
| community | not in export | paper | 822 | 58,658 | 73,191 |
| single cell / genome | in export | no paper | 250 | 8,418 | 9,153 |
| single cell / genome | in export | paper | 56 | 5,990 | 8,026 |
| single cell / genome | not in export | no paper | 2,479 | 43,953 | 48,155 |
| single cell / genome | not in export | paper | 367 | 6,340 | 7,814 |
- 3,081 ENA seeds are already in the export, most under other sources
  (GOLD, DOI list); the "1,372 ENA studies" count is only those whose seed
  row is ENA.
- Gap: 8,619 community studies, about 305k samples and 377k runs, not in
  the export. Random title check: almost all marine (seawater, sediment,
  coral, oyster, EMO BON, cruises); a few soil/host titles (233 of 8,619
  match soil/gut/wastewater words) that curation would remove.
- 4,174 of them are 1-sample projects (mostly JGI one-BioProject-per-sample
  metagenomes and sorted cells). 3,380 have 10+ samples.
- Paper link: "paper" = publication_resolution_status resolved*; 8,990
  seeds are openalex_no_resolve_reprocess.
- Sample counts are per seed and can overlap between umbrella projects.

**Why the 222 dropped (answered 2026-12-04, `data/audits/why_dropped.csv`).**
- An export bug, not curation. All 222 home no samples or runs (0),
  but each has assay entities (median 2, max 7). The rerun loader
  makes one ASSAY entity per assay, and create_entity gives each a
  home EntityStudy link.
- The export's analysis-only rule ("linked to entities but homes no
  sample or run") counted those assay links. So every paper-only
  multi-assay study looked like a reanalysis paper and lost its
  projectMetadata row(s).
- All 222 still have FAIRe values (median 37 study-wide, 49 in all),
  completed MAP_FAIRE tasks and relevance relevant/unknown.
- In the 30 controls, the 5 with assay entities also home samples.
- Fix: exports/faire.py now counts only links to shareable entities
  (samples, experiment runs, sequencing runs). Test:
  tests/unit/test_llm_rerun_loader.py::test_paper_only_study_with_assay_entities_is_still_exported
  fails on the old code and passes now.
- Redo with `TABLES=projectMetadata` in cluster/run_export.sbatch, then
  the strict copy and fill summary.

**Figures from 2026-12-04 (user):**
- PNG only.
- More distinct greys: dark #5f5e59, mid #a9a8a1, light #e3e2dc (were
  #8a8983 / #bdbcb5 / #e7e6e1).
- The "usual"/"m3" hand lists count with the DOI list in
  study_sources.

**Headline counts by paper access** (`figures/dataset_counts.csv`, made
by `scripts/explore/dataset_counts.py STRICT_DIR OUT_CSV
LIBRARY_STRATEGY_CSV`). These are from the 12-04 export, before the
222 fix.

| Count | All | Full text read | Paywalled (no PDF) | No paper (repository only) |
|---|---|---|---|---|
| projectMetadata rows | 7,747 | 4,270 | 965 | 2,512 |
| Studies | 6,880 | 3,403 | 965 | 2,512 |
| Studies with samples | 4,935 | 2,418 | 377 | 2,140 |
| Studies with libraries | 3,350 | 1,850 | 176 | 1,324 |
| Studies with ENA AMPLICON runs | 1,781 | 1,217 | 69 | 495 |
| Studies the paper calls metabarcoding | 2,142 | 2,142 | 0 | 0 |
| Paper only (no samples, no libraries) | 1,945 | 985 | 588 | 372 |
| Samples (home study) | 439,045 | 333,961 | 18,800 | 86,284 |
| Libraries (home study) | 386,570 | 269,563 | 22,902 | 94,105 |
| BioProject accessions | 3,755 | 2,079 | 368 | 1,321 |

Other counts (all studies only):
- samples listed by more than one exported study: 25,663;
- samples with coordinates: 302,255;
- samples with a date: 368,028;
- shared libraries: 25,446;
- libraries whose studies are all outside the export: 281 (to check).

**New PDFs (data/new_pdfs_2026-11-12, 311 PDFs).**
- The match on 2026-11-12, against the Nov 9 snapshot: 27 matched a
  study by DOI, 65 by title, and 216 had no study.
- Title screen with apply_curation.text_category: 149 marine or
  aquatic, 93 unclear, 67 clearly not (29 medical, 31 terrestrial,
  6 engineered, 1 other host).
- By year: 116 from 2026, 53 from 2025.

### A3. Access and completeness

How much does a paywalled paper cost in metadata? Medians from study_table:

| Access | Studies with samples | Sample completeness | Method completeness |
|---|---|---|---|
| Full text | 2,364 | 0.47 | 0.40 |
| Paywalled | 373 | 0.18 | 0.00 |
| No linked paper | 2,099 | 0.24 | 0.13 |

Method completeness counts studies with any assay row (3,625, 965 and
2,512). For paywalled studies, nearly all methods are invisible.

- **Plot:** violin or box plots of the two scores by access.
- **Caveat:** this partly measures our own pipeline, which could not read
  the paper. That is the point, but say so.
- **Cost:** small.

### A4. Has reporting improved over time?

Median completeness by sampling period:

| Period | Studies | Sample completeness | Method completeness |
|---|---|---|---|
| ≤2010 | 327 | 0.41 | 0.13 |
| 2011–14 | 727 | 0.41 | 0.27 |
| 2015–17 | 664 | 0.47 | 0.40 |
| 2018–20 | 875 | 0.35 | 0.13 |
| 2021–23 | 591 | 0.35 | 0.13 |
| 2024+ | 142 | 0.29 | 0.13 |

At first sight, reporting peaked in 2015–17 and then fell. **This is likely
confounded:**
- newer data more often has no paper yet (no_publication);
- the paper corpus may be older.

Re-do it within full-text studies only before believing it. If it holds, it
is a strong point: the MIxS and MIMARKS standards did not stop the decline.

- **Plot:** a line per score, with a band for the interquartile range.
- **Cost:** small.

### A5. Same thing, many spellings (the vocabulary problem)

- How many distinct strings name the same extraction kit? For example,
  "DNeasy PowerSoil Kit (Qiagen, Hilden, Germany)", "DNeasy PowerSoil Kit
  (Qiagen)", "PowerSoil", and so on.
- Of the `other:` values left by the strict correction, how many collapse
  to a controlled term? See `review_other.csv`: 29,185 distinct values in
  1,095,831 cells.
- **Plot:** for the 10 most common kits, the number of variant spellings,
  next to the number of studies.
- **Cost:** small. Normalise with the regexes used in A7.

### A6. Map of what is known

- **Plot:** a global map of sample locations (mean lat/lon per study, or
  every sample), coloured by completeness, with a marginal histogram of
  depth.
- **What it shows:** coverage gaps (Southern Ocean, the Indian Ocean, the
  deep sea), and whether well-sampled regions are also well reported.
- **Cost:** small. Use cartopy, or plain lat/lon with coastlines.

## B. How methods differ (between papers and over time)

### B1. Technology shifts

Share of studies using each technology, by sampling period. Shares are among
studies reporting the field.

| Share | ≤2010 | 2011–14 | 2015–17 | 2018–20 | 2021–23 |
|---|---|---|---|---|---|
| 454 | 36 | 22 | 4 | 1 | 0 |
| Illumina | 67 | 83 | 97 | 95 | 94 |
| MiSeq | 24 | 49 | 65 | 38 | 35 |
| NovaSeq | 8 | 7 | 15 | 51 | 48 |
| Nanopore | 2 | 3 | 3 | 5 | 4 |
| PacBio | 7 | 6 | 6 | 5 | 4 |

Base: platform reported in 4,460 studies, instrument in 3,288. These are
clean, textbook transitions: 454 → Illumina, then MiSeq → NovaSeq.

- **Plot:** stacked area by year.
- **Caveat:** "Pre-2010 NovaSeq" means old samples sequenced later, so
  sampling year is not sequencing year. Prefer run or release date from
  ENA/SRA, which the database has.

### B2. Bioinformatics shifts

| Share | ≤2010 | 2011–14 | 2015–17 | 2018–20 | 2021–23 |
|---|---|---|---|---|---|
| ASV/zOTU (vs OTU) | 4 | 6 | 15 | 25 | 35 |
| SILVA | 40 | 38 | 52 | 61 | 66 |
| Greengenes | 10 | 19 | 10 | 3 | 3 |
| PR2 | 4 | 5 | 8 | 8 | 8 |

Base: clustering approach in 2,371 studies, reference database in 2,483.
This shows the OTU → ASV transition (DADA2 appeared in 2016) and
Greengenes being abandoned (last update 2013, until Greengenes2 in 2022).

**Point for the paper:** combining studies across this transition mixes
non-comparable units.

### B3. Marker genes over time

- 16S is steady, at about 75–85% of studies.
- 18S is about 20–27%.
- COI rises from 4% to 12% by 2018–20.
- 12S (fish eDNA) goes from 0% to 8%.

The 2024+ numbers are too few to use. A finer split is worth doing:
- 16S region (V4 515F/806R vs V3–V4 vs V1–V3), from target_subfragment
  or the primers;
- primer-pair diversity: the number of distinct pairs per marker, and how
  dominant 515F/806R is.

### B4. Does sample type drive processing?

Most common extraction kit by sample type. Study level; the shares are
within each column (kits named in 771 studies).

| Kit | Water (409) | Sediment (224) | Host/tissue (138) |
|---|---|---|---|
| PowerSoil | 18% | **46%** | 22% |
| PowerWater | **13%** | 1% | 1% |
| Blood & Tissue | 11% | 2% | 15% |
| FastDNA | 3% | 11% | 5% |
| Other / unnamed kits | 37% | 29% | 33% |

As expected, PowerSoil dominates for sediment and PowerWater is used almost
only for water. But PowerSoil is also the most used kit for water, at 18%.

- **Next:**
  - do the same at sample level;
  - add pore size: the median is 0.22 µm everywhere, so show the
    distribution instead (0.22 / 0.45 / size-fractionated);
  - look at storage: preservative by sample type and by period;
  - look at depth.
- **Plot:** a heatmap of kit × sample type, or a mosaic plot.

### B5. Do platforms (or other methods) change the biology we see? (needs data)

Do platform, primer, kit or pipeline change observed richness or
composition?

- **Raw reads:** downloading reads and reprocessing is weeks of compute and
  storage. It is a project of its own.
- **Cheaper route: MGnify.** MGnify has already run its uniform taxonomy
  pipeline on many ENA amplicon and metagenome runs. We can fetch
  per-run taxonomic abundance tables over its API, without raw reads, and
  join them on run accession. MGnify is already in the repository
  (seed_discovery). The first step is to count how many of our 386,851
  runs have an MGnify analysis; that is a short internet job on the
  cluster.
- **Confounding is severe.** Richness depends on sequencing depth, marker
  and region, sample type, and the pipeline. Two designs are honest:
  - Within-study contrasts: studies that ran the same samples on two
    platforms or with two primer sets. A2-style queries can find them.
    These are few but clean.
  - A mixed model: richness ~ platform + marker + sample type + depth
    (rarefied) + (1 | study). It controls for study, and uses MGnify
    output so the pipeline is constant.
- **Plot:** rarefied richness by platform, within a marker and sample type,
  with study random effects. A forest plot of the effects.
- **Cost:** large. Do it last, and only if the MGnify coverage count looks
  good.

### B6. Short ideas, not yet checked

- How often negative and positive controls are reported, by period and by
  journal or field.
- Replication: biological and PCR replicates by period.
- Data deposition: lag between sampling and release (needs ENA dates).
- Studies that reuse other studies' samples: the 38,435 shared samples.
  Which datasets are reused most, and do the reusing studies restate the
  original metadata?

## Suggested order (revised 2026-11-30, after user feedback)

1. O1 (done) and A1 (funnel): turn A1 into a script and a figure.
2. A2 (where details live). The core argument; one cluster script.
3. B4 (sample type → processing), building on O1's sample-type classes.
4. A5 and A6.
5. B5: count MGnify coverage, then decide.

A3 and B1–B3 stay as supporting numbers only.

### A2f. One-pass additions: ENA, new PDFs, MG-RAST, 8 unflagged (plan, 2026-12-04)

User decisions (2026-12-04): present current results and figures as they
are; add the following, then remap and export once.
- All 8,619 ENA community studies not in the export
  (`cluster/seeds_ena_community_2026-12-04.csv`, from ena_check.csv
  kind=community, status=not_in_export; 822 rows have a DOI). Not the 2,846
  single-cell / genome seeds.
- The 311 new PDFs (data/new_pdfs_2026-11-12), through the Claude API with
  the new ENA papers, in one batch.
- The MG-RAST marine/freshwater projects (~150 expected), chosen by
  `scripts/explore/mgrast_select.py` on the samples' own environment fields.
- Unflag 8 of the 9 studies from the not-marine screen:
  `curation/study_keep_2026-12-04.csv`, applied by the curation run
  (`apply_curation.py --keep`, run_curation.sbatch passes it when the file
  exists). STUDY-9be2d70a0453 stays out: its full title is "deep
  terrestrial subsurface" rock.
- Loose duplicate strict files in data/snapshots/ deleted (identical to
  faire_2026-12-04_strict/).

Code changes: run_discovery.sbatch takes several SEED_FILEs, keeps
citation expansion off by default (otherwise --until-empty would work
through the ~679k pending citation lookups) and refuses to start while a
database-writing job runs; match_new_pdfs.py reads with immutable=1.

**Run order (one pass):**
1. Cluster prep (login node): back up the DB; copy the new PDFs into
   data/local_pdfs; `match_new_pdfs.py --apply` (records DOIs on
   title-matched studies, writes no_study_seeds.csv); mgrast_select.py
   (read-only).
2. Discovery (service, internet): ENA seeds + new-PDF seeds in one job.
   Fetches BioProject/BioSample/ENA run metadata, papers, PMC text, OA PDFs.
3. MG-RAST: seeds + a loader for MG-RAST sample metadata (the main
   pipeline has no MG-RAST sample fetcher), written while 2 runs, from the
   mgrast_select result.
4. Curation (run_curation.sbatch: audit, dry run, review, apply) over the
   whole DB, with the keep list. Removes non-marine samples of new studies.
5. Claude extraction for every full-text study not in the 11-30 rerun
   (new ENA papers, new PDFs, the 8, MG-RAST papers): study list ->
   build_bundle (cluster) -> claude_batch (local) -> load (cluster).
6. Remap -> sharded export -> strict copy + fill summary -> figures,
   tables, website data.

**MG-RAST selection (2026-12-04, data/audits/mgrast_select.csv).**
mgrast_select.py by sample environment: keep_samples 249 projects (6,373
samples), keep_title 16 (38), leave_out 515 (16,648). Too loose: MG-RAST
environment fields are often filled with a default, so gut and clinical
projects read "marine" (periodontitis, infertility, bovine metritis,
C. elegans gut, anaerobic digestion). Final list by hand from the 265
titles: `curation/mgrast_keep_2026-12-04.csv`, 101 projects, 3,791 samples,
5 with a paper. Kept: clear marine, coastal, marine-host (sea lion, shark,
oyster, cockle, sponge, coral, sea urchin) and freshwater (lakes, rivers,
reservoirs, wetlands, creeks) projects. Left out: host/clinical,
engineered (sludge, reactors, drinking-water filters), soil, pitcher plant,
hot springs, glacier ice and snow, groundwater and deep subsurface, Andean
salt flats, cultures and microcosms, and code-named projects with no
readable habitat (Y1-3, W1-6, psaA, OGS_1/2, ts_mg ...).

**Discovery progress (2026-12-08/09).** Two 48 h jobs finished only 234
DISCOVER_IDENTIFIERS tasks: 3,135 leftover tasks from 2026-09-08 to
2026-10-28 (2,629 from 09-11) sat ahead of the 8,626 new seeds (claim
order is priority, then created_at), and they ran 2 to 45 min each.
Fix: new-seed tasks moved ahead (`priority = priority - 1000` for
DISCOVER_IDENTIFIERS pending/retry_pending created >= 2026-12-04; undo with
+ 1000), TASK_TIME_LIMIT=600 (task over 10 min -> manual review), restart.
After that: 381 studies in 15 h (~25/h, so ~14 days for the rest at that
rate). last_error on completed tasks is often left from an earlier failed
attempt (never cleared), not from the run that completed.

**Discovery job changes (2026-12-09, commits 2c9b9e7, 6b75302).**
run_discovery.sbatch: optional TASK_TIME_LIMIT; queues its own successor
at start (afterany), cancelled when the script finishes or fails within
30 min; CHAIN_MAX (default 6) caps the chain; continuation jobs skip
ingest-seeds; refuses to start beside another running faire_discovery job;
release-stale-claims --stale-after-minutes 0 before the worker. worker
--progress-every N (job default 5) prints "N completed this run, M set
aside, about K left" to the .out log, from one count at the start.

**MG-RAST loader (2026-12-09).** `cluster/seeds_mgrast_2026-12-04.csv`
(101 seeds from the keep list, dataset_id = mgp id, repository mgrast,
"/abstract" stripped from one DOI) -> ingest-seeds gives each study an
mgrast_project_id identifier. `scripts/apply_mgrast_physicochemical_enrichment.py`
(existing sample loader) gains --projects (keep list only), --runs (one
experiment_run per mgrast_datasets row, linked to its sample: lib_id and
seq_run_id = MG-RAST dataset id, or its single INSDC run accession;
filename, checksum, download URL .../download/mgmX?file=050.1 as
associatedSequences, platform, instrument; target_gene on the sample) and
--enqueue-discovery (DISCOVER_IDENTIFIERS for the 5 with a DOI). Dry run by
default; MG-RAST DB opened immutable. Primers, assay type and
library_strategy are not loaded (no sample/run-level mapping rule).
MG-RAST-only studies have no identifier DISCOVER_IDENTIFIERS can resolve,
so they are not queued for it.

### A2h. Discovery job ended early with exit 1 (2026-12-10)

Job 96526 stopped after 31,560 s (8.8 h) with exit 1. Its .err log ended in a
faulthandler stack dump through cli.py. That dump is the worker's hard
backstop: a task ran 300 s past TASK_TIME_LIMIT without SIGALRM getting
through (stuck in C code or a blocking call), so the whole process exited.
The chain kept successor 96527, but plain release-stale-claims would have
sent the same task back to the queue to hang again.

Fix:
- release-stale-claims takes `--hung-after-seconds N`. An in-flight task that
  started more than N s ago goes straight to manual review, with last_error
  starting "hung:". Others are retried as before.
- run_discovery.sbatch wraps all three worker calls in run_worker(). On a
  nonzero exit it releases claims with `--hung-after-seconds
  ${TASK_TIME_LIMIT}` and starts the worker again within the same job. It
  gives up (exit 1, chain logic as before) after MAX_WORKER_RESTARTS
  (default 20), or after two failures in a row within 2 minutes of start.
- The job-start release also uses `--hung-after-seconds`.
- Test: test_release_stale_claims_sends_a_hung_task_to_manual_review. The
  loop was checked with a stub worker: fail-once-then-ok, and fail-always
  (gives up after 2 quick failures).

To find hung tasks: `status='manual_review_required' and last_error like 'hung:%'`.

Follow-up: job 96607 (chain job 4, still the old script because the repo
was not pulled) released the stale claim, reclaimed the same task
(PRJEB72878 / ERP157677, STUDY-d91423b86ac544fdb7a9) and hung again after
about 2 min of network calls. The dump was `Timeout (0:15:00)!` (600 s limit
plus 300 s grace) inside merge_study_into, deduplication.py:116: the bulk
`UPDATE <table> SET study_id` that re-points a merged study's rows. It
failed after 1,050 s (under 1,800 s), so the chain cancelled its successor
96633. All study_id indexes are defined in the migrations, so the working
guess is volume: a study with very many raw_facts/standardized_values rows,
rewritten on Lustre with a rollback journal (no WAL).
cluster/db_steps/diagnose_hung_tasks_2026-12-10.sh (read-only) prints the
indexes, each hung task's study and the studies that share its identifiers,
and their row counts per table. It is to be queued with the next job. A later
db step without a time limit will finish those merges.

### A2i. "About N left" reset with every job (2026-12-12)

Job 96648 started at about 11,623 tasks queued; the job before it had
ended at "about 8,938 left". No work was lost. Every task commits on its
own. The old counter counted all task types once at the start and
subtracted what the run finished. But a finished DISCOVER_IDENTIFIERS
queues CHECK_COMPONENT_SETTLED (it defers and comes back, then queues
MAP_FAIRE), plus a few primer-reference discoveries, and those new tasks
were never added. So the next job's start count was barely lower, and
the 2,685 "completed" included settle checks and mapping, not only
studies.

Fix: the progress line counts studies (DISCOVER_IDENTIFIERS) apart from
follow-up tasks, and it prints after every Nth finished study. It falls
back to all tasks when no study is queued. Test:
test_progress_counts_studies_apart_from_the_tasks_they_queue.

### A2j. Exported studies whose title is not marine: JGI GOLD hub records (open, 2026-12-12)

Found while building the reuse figure (M2). 413 of 7,605 exported studies
have a title with a non-marine word: human, stool, fecal, gut, oral,
patients, milk, cheese, soil, rhizosphere, sludge, wastewater and so on.
They hold 29,083 home samples.
- By source: CNCB GSA 200, JGI GOLD 110, seed DOI list 61, ENA 22,
  Qiita 9, MGnify 7, several sources 4.
- Relevance flags: 239 "relevant", 174 "unknown".
- Some are legitimate: fish-pond water, zooplankton gut in the Baltic, an
  urban river, estuarine food webs.

Many of the JGI GOLD ones are hub records. The title does not describe
the samples attached to it:
- "Human feces microbial communities from individuals in Italy"
  (STUDY-4babb3d43c74): 1,163 samples, mostly coastal sea water and ocean
  water, plus NCTC and JCM culture-collection strains (SAMD and SAMEA
  accessions).
- "Human lung microbial community from USA" (STUDY-f52316b7c62e): 691
  samples, including Baltic Sea and Primorsky Krai samples.
- "Soil, rhizosphere, and roots ... oilseed rape" (STUDY-c90933897485):
  1,156 samples, Hokkaido wetland soil.
- "Dairy cheese ... INRA" (STUDY-ded3e3dc1fa4): 292 samples with no
  metadata at all.

So the per-sample marine screen kept marine samples, but the samples sit
under wrong study records: GOLD study to sample links. Some records also
keep non-marine samples (soil).

Separately, a few repository records carry an unrelated paper; that is
how they got program tags from paper text (A2/W2). Example:
STUDY-06deee1c406b "Forest soil microbial community from Canada" has an
IODP Expedition 349 South China Sea paper.

To do in the curation step of the one-pass plan (A2f), not done yet:
1. Re-check GOLD study to BioSample links. Is each sample's BioProject the
   GOLD study's own?
2. Re-screen the 413 by title and sample content.
3. Decide with the user: drop, re-home the samples, or retitle.

Until then, numbers that group by study (reuse ranking, per-study lists)
carry these records.

Follow-up: A2k (per-sample audit, cause, fix).

### A2k. Samples filed under the wrong study: audit and fix (2026-12-12)

User request: keep all samples, but make each one point to its own
study and title; a sample under the wrong paper gets that paper's
metadata. Also: is this only JGI GOLD, and did the "not marine" study
flags drop marine samples?

Cause (traced with scripts/explore/hub_provenance.py on the cluster):
1. SAMEA/SAMD-as-UID bug (data_integrity_audit.md Finding 1): efetch
   read the digits of a SAMEA/SAMD accession as an NCBI UID and returned
   an unrelated SAMN sample.
2. `_resolve_sequence_source_identifiers` resolved those wrong samples to
   their BioProjects (source external_identifier_sequence_accession_resolution).
3. Discovery fetched those BioProjects (up to 300 samples each) and
   resolved their samples again: a snowball.
4. Separately, reanalysis papers took the public datasets they cite as
   their own samples.
The November curation missed most of it: it exempted extra BioProjects
of GOLD studies (verdict jgi_gold) and kept paper-cited projects.

Snowball guard (handlers.py `_sequence_source_identifier_values`):
accessions added by a BioSample fetch or by sequence resolution are no
longer resolved to more projects. Seed and paper-scan accessions still
are. Test: test_fetched_and_resolved_accessions_are_not_resolved_again.

Audit: scripts/explore/sample_project_audit.py on the strict export
(7,605 studies). Each INSDC sample's real project comes from the local
ENA crawl (126,305 samples) or ENA (284,628 samples, 949 queries; one
batch of 100 timed out). A sample is "own" if a real project is one of
its study's projects.
- 439,045 exported samples: own 202,625, foreign 111,690, unchecked
  124,730 (non-INSDC accessions, or ENA has no project).
- 603 studies hold at least one foreign sample: 162 only foreign,
  313 at least half, 128 under half.
- Not only GOLD. Studies with a GOLD source: 314 studies, 56,507 foreign
  samples. Other sources: 289 studies, 55,183 foreign samples. By
  sample, the others are MDP 24,311, ENA 11,640, Qiita 6,554, MGnify
  6,088, MDP+Qiita 3,998, CNCB 1,235.
- Largest: STUDY-c284867d8519 (GOLD, sponge CO2) 7,101 of 7,153 foreign;
  STUDY-4767bbc5b065 (ENA, "PAFTOL Angiosperms") 6,415; STUDY-1a54865d2803
  (MGnify, endemic/cosmopolitan taxa reanalysis) 4,063.
- Only 2,363 foreign samples belong to a project another exported study
  holds. 109,282 belong to 7,728 projects that no exported study holds
  (6,505 of them with one sample here: the UID bug's random picks); 45
  have no BioProject.
- Real project titles (ENA, scripts/explore/fetch_project_titles.py,
  7,800 projects, 7,792 with a title), classified with
  marine_audit.categorize (title, then description), by sample:
  marine 47,430; unclear 33,655; terrestrial 11,290; freshwater 9,362;
  medical 8,775; other_host 693; engineered 485.

Outputs: data/audits/sample_audit/ (sample_audit.csv, study_audit.csv,
true_projects.json cache, foreign_project_titles.csv).

"Not marine" studies (1,712 flagged not_relevant): none had a marine or
freshwater sample, and all had non-marine titles. They are fine. But
project-level drops in the November curation removed marine projects
(Tara, Sponge Microbiome, Blanes Bay, freshwater lakes), some because the
samples stored for them were bug-chain strangers.
cluster/seeds_recover_dropped_2026-12-12.csv brings back 224
marine/freshwater projects (about 19,627 samples).

Fix: scripts/rehome_samples.py, run on the cluster by
cluster/db_steps/rehome_2026-12-12.sh. Inputs in cluster/rehome/:
- sample_audit_foreign_2026-12-12.csv: the 111,690 foreign rows;
- project_titles_2026-12-12.csv: ENA titles for the seed records;
- drop_projects_2026-12-12.csv: 431 no-study projects (16,642 samples)
  whose title classifies non-marine and whose title and description have
  no water or marine word. Keyword classes alone were wrong too often
  (a reef sponge and a coral necrosis study came out "medical",
  "aquatic metagenome" came out "terrestrial"), so anything watery is
  seeded instead and the normal marine check decides.
Steps:
1. Backup copy of the database.
2. Pass 1:
   - move samples (with runs, raw facts, links) to a study that owns
     their project (primary identifier, or in its exported project list;
     a paper citation is not ownership);
   - the old study keeps a shares_accession_with link only when its own
     paper cites the project;
   - the old study loses the chain identifiers;
   - samples of drop-list projects are deleted (action deleted), or
     unlinked when another study links them;
   - projects with no study get a seed (rehome-<project>);
   - all recorded in curation_exclusions (rehomed / deleted / unlinked).
3. Ingest those seeds (about 7,300 projects) and the 224 recovery seeds;
   their discovery tasks go to the front of the queue (priority -3000).
4. Pass 2 moves the remaining samples into the new seed studies. Emptied
   studies with a non-marine title are flagged not_relevant.
5. MAP_FAIRE for every affected study, at the front of the queue. Moved
   samples lose the values copied from the wrong paper; re-mapping their
   new study rebuilds them.
Tests: tests/unit/test_rehome_samples.py (6).

Cost: the seeds add about 7,500 studies to discovery, each fetching up to
300 samples, ahead of the existing backlog. Expect some of the "unclear"
ones to be flagged not marine by discovery.

After the step: check data/audits/rehome-2026-12-12/ (pass1, pass2,
emptied_studies.csv, drops.csv), then re-export and rebuild site data and
figures (reuse.png, pipeline counts).

Interim export (user plan, 2026-12-12): export once the relinking is
re-mapped, while discovery goes on, so the site and CSVs show correctly
linked data in a day or two; export again when discovery is done.
- Queue order problem: the seed DISCOVER_IDENTIFIERS tasks and the
  affected studies' MAP_FAIRE tasks both got priority -2900, and the
  queue breaks ties by creation time, so about 7,500 discoveries would run
  before the re-mapping.
- cluster/db_steps/snapshot_after_rehome_2026-12-12.sh (next job start,
  before the worker): runs every pending MAP_FAIRE, reports what is left,
  then copies the database to
  data/snapshots/fair_ocean_rehome-2026-12-12.db.
- Export scripts accept a copy: with DB_FILE outside data/fair_ocean.db
  they skip the "writer job running" check and read without locking
  (FAIR_OCEAN_SQLITE_IMMUTABLE=1); study_access.py now opens the database
  with immutable=1.
- In the interim export, the new seed studies carry their ENA title and
  sample-level metadata only; discovery adds papers later.

Run 1 (job 96945, 2026-12-12 19:01, cancelled during pass 2):
- Backup done. Recovery projects already held: 79 of 224.
- Pass 1: 82,508 of 111,690 foreign samples found as sample entities;
  4,961 moved to 55 existing studies (3,643 keep a reanalysis link);
  2,431 projects (77,547 samples) to seed; drop list 15,667 samples in
  365 projects: 14,930 deleted, 737 unlinked. 8 studies emptied, 4
  flagged not_relevant. 57 min, mostly the drops.
- Seeds: 2,431 rows gave 1,912 new studies and 519 merged; recovery 224
  gave 81 new and 143 merged. 2,093 new discovery tasks moved forward.
- Pass 2: 61,126 to move to 1,890 studies (10,857 keep a link); 18,213
  samples in 548 projects still without an owner; about 35,000 moved
  (about 12 samples/s) when cancelled.
Problems found:
1. entities.parent_entity_id had no index. SQLite does not index foreign
   keys, and 10 foreign keys had none, including
   standardized_value_evidence.fact_id (used by rediscovery deletes) and
   validation_results. Migration f3a8d2c91e07 adds all 10; every foreign
   key in a migrated database is now indexed (checked by comparing
   pragma index_list with pragma foreign_key_list).
2. ingest-seeds joins a seed to any study holding the identifier, so 519
   rehome seeds joined hubs or citing studies that hold the project
   through the bug chain or a paper. Not owners, so pass 2 left those
   samples in place (the 548 projects). Fix: ingest-seeds --primary-only.
3. Discovery fetches every BioProject a study holds, whatever the
   identifier's source (handlers.py, the _resolve_repository_sources
   loop). The snowball guard only stops new resolution, so bug-chain
   project identifiers left on hubs would pull the samples back on any
   rediscovery, and they also feed the export's project_id. Fix:
   rehome_samples.py --cleanup removes chain-sourced, non-primary project
   identifiers unless the study's own samples belong to the project
   (cluster/rehome/supported_projects_2026-12-12.csv: 7,605 exported
   studies, 7,102 supported pairs), plus seed records joined to a
   non-owner.
4. 29,182 foreign samples were not found as sample entities, although
   the export names samples by entity.external_identifier. Run 2 writes
   not_found.csv with what the database holds under each accession.
Run 2 (same step file, outputs in data/audits/rehome-2026-12-12/run2/)
continues safely: moved samples are skipped, and the run-1 backup is kept.
Run 1b (job 96946, chain successor that started on its own after the
cancel, with the old step script and the new rehome_samples.py): pass 1
moved 25,867 samples to 860 studies; the run-1 backup was kept or
overwritten (not checked).

Run 2 (job 96949, 2026-12-12 22:07):
- Migration f3a8d2c91e07 applied; index present.
- Cleanup: 4,509 of 4,917 chain-sourced project identifiers removed
  (3,051 in exported studies); 589 of 2,655 rehome/recover seed records
  removed as joined to a non-owner.
- Not found: 15,628, all deleted (14,277) or unlinked (1,351) by the
  non-marine drop list.
- Pass 1: 0 moves left; 543 projects (16,454 samples) seeded; 37 samples
  in 8 non-marine projects removed; 48 studies emptied, 16 flagged
  not_relevant.
- Seeds (--primary-only): 543 new, 0 merged. Recovery: 22 new, 202
  joined their owner. 565 new discovery tasks moved forward.
- Pass 2: 16,415 samples to 517 studies (9,375 keep a reanalysis link);
  39 samples in 26 projects still without a study; 3 removed.
- Recovery seeds by study status afterwards: unknown 206, relevant 14,
  not_relevant 4. The 4 (PRJEB1788 Tara prokaryote fraction, PRJDB5614,
  PRJEB26919, PRJNA33179) joined STUDY-dde12dccd54e, a not_relevant GOLD
  hub holding them as primary through its own seeds.
- Fix: cluster/db_steps/rehome_fixup_2026-12-13.sh: the hub gives up the
  four (identifiers, recovery seed records; curation_exclusions rule
  rehome_recover_from_hub), they are ingested as their own studies, the
  26 leftover projects are ingested, pass 3 moves their samples,
  MAP_FAIRE goes to the front (priority -6000, ahead of discovery).

Tests: 8 in tests/unit/test_rehome_samples.py. Full suite: 3 failures in
test_extraction_faire_fields and test_llm_benchmark (taxonomy concepts,
files not modified here), not looked into yet.

### A2l. Interim export after the rehome: audit (2026-12-14)

**Jobs.** 96949 (rehome run 2 + snapshot step): 1,072 MAP_FAIRE completed, 0
failed; 0 pending and 0 set aside at the copy (Dec 13 08:15). Export 96987
on data/snapshots/fair_ocean_rehome-2026-12-12.db -> faire_2026-12-rehome
(strict): projectMetadata 20,405 rows, sampleMetadata 623,739,
experimentRunMetadata 568,307; access no_publication 14,150, no_fulltext
2,074, fulltext 5,165. Fixup step queued in pending/. Logs have no key (the
grep check on the login node matched every line because NCBI_API_KEY was
unset there).

**Export vs 12-04.** Studies 7,605 -> 18,779 (7,583 in both, 22 gone,
11,196 new). New studies are the ENA seeds of the one-pass plan (A2f),
not yet curated: 5,747 with samples (non-marine samples not removed yet),
4,553 with no samples (waiting for discovery), the rest DOI-only. Exported
studies with no samples: 7,784 (12-04: 2,769).
Gone (22): 19 emptied by the rehome with non-marine titles (human feces,
soil, wastewater, permafrost); GOS (391 samples now under PRJDB2078 and
PRJEB8968 studies, paper link kept); "Changes in Marine Prokaryote
Composition" (71 samples now under PRJEB17856, same DOI); "Coral-infecting
parasites in cold marine ecosystems" (STUDY-ccd3aed0dec8, DOI only, not in
the rehome; unexplained, check in the DB).

**Per-sample audit (data/audits/sample_audit_rehome/, cache reused).**
own 435,192; foreign 50,798; unchecked 133,978; 357 studies with a
foreign sample (12-04: 111,690 foreign, 603 studies).
| Foreign samples | n |
|---|---|
| not in the 12-04 export (fetched since, never audited) | 30,072 |
| same study, foreign before too (not fixed) | 19,852 |
| same study, own before (lost a stray identifier) | 404 |
| other study before | 470 |
Of the 19,852 not fixed: 15,555 never planned (skipped), 3,704 listed as
deleted/unlinked in not_found.csv, 593 in drops.csv.

**Two gaps in scripts/rehome_samples.py.**
1. It treats entities.study_id as the sample's only study. A sample entity
   is unique per accession, but entity_studies can link it to several
   studies. Moves and drops remove only the home link; the other wrong
   links stay, and the sample shows up under one of them next time
   (SAMD00013511: dropped from STUDY-1a54865d2803, then -9ecb5abe71e3,
   then -ca41a115771e; exported under -0429e5b93e32).
2. Line 115 skips a sample when its home holds the real project as
   is_primary. All 15,555 skipped samples sit in 199 studies that hold the
   project as primary but export a different project_id. Some may be real
   (JGI GOLD studies span one BioProject per sample); some look wrong (the
   mOTUs methods paper holds PRJDB5777; a sponge reanalysis holds
   PRJEB36282 and PRJEB6608).
Diagnostic (read-only, snapshot): scripts/explore/diagnose_foreign_samples.py
with cluster/rehome/foreign_after_rehome_2026-12-14.csv -> entities.csv
(home + every link) and holders.csv (who holds each project, primary,
source, created). The fix waits for that output.

**Website.** Not updated from this export yet: it mixes in uncurated ENA
seed studies and still has the foreign samples above.

**Diagnostic 1 result (data/audits/foreign_diagnosis_2026-12-14, snapshot).**
All 50,798 found as sample entities (one each). Links: 45,127 have 1,
5,671 have 2-19 (9,560 shares_accession_with links in all).
STUDY-ccd3aed0dec8 (coral parasites) is canonical_status merged; its DOI
is exported under STUDY-952adf747698. Fine.
| Who holds the sample's real project | Samples |
|---|---|
| no study at all | 21,550 (54 home studies, 807 projects; only 3,437 were in the 12-12 rehome input) |
| home study, as primary (gold 12,428, ena 8,096, mgnify 197) | 20,710 (260 studies) |
| home study, non-primary (citation or chain) | 6,349 |
| another study as primary, sample not linked there | 2,058 (16 linked) |
| only non-primary holders | 115 |
Home-primary group: mostly real ownership the audit misread, because
export project_id shows one project per study: JGI GOLD studies with one
BioProject per sample (Saline lakes 995 projects / 995 samples, Lake
Mendota 471/471, deep groundwater 353/353, mats 185/185), ENA umbrellas
with child projects. Wrong: mOTUs methods paper (STUDY-4302ccc56ad6, 456
projects from gold+ena+mgnify). Non-marine GOLD studies still exported
(A2j): human fecal (STUDY-6c6eb104fef8), B10K birds (STUDY-4b415580cdd5),
mycorrhizal fungi (STUDY-f2cb5f148bb7).
No-holder group: 18,113 of 21,550 were fetched after 12-04 into 54 hubs:
human lung (STUDY-f52316b7c62e, 5,834), Catenovulum genome (2,187),
sediment/water methods (1,256), Takifugu genome (1,222), ectomycorrhizal
(1,066), sponge pyrosequencing (1,013), Guillardia theta (884)...
Question: are hubs still being filled (sample-level stray identifiers
that the project-level cleanup left)? Diagnostic 2 adds entity/link
created_at and home_identifiers.csv. The snapshot predates any discovery
after the cleanup, so "still happening" needs the live DB or a later
snapshot.

**Diagnostic 2 result (foreign_diagnosis_2026-12-14b): two leaks.**
Foreign samples by entity created_at: Sep-Nov 12,749 (all have a holder);
Dec 4-7 19,669 (no holder 17,769); Dec 8-12 10,381 (no holder 344);
Dec 13 4,412 (no holder 3,437).
1. Deleted samples come back. All 4,390 sample entities created on Dec 13
   05-14 UTC (the snapshot step's MAP_FAIRE, no discovery running) are
   samples the rehome deleted (4,387 in not_found as deleted, 3 in
   drops); some were also deleted by the November curation
   (bp_foreign_hub / bp_non_marine, curation-2026-11-11) and came back
   before. Cause: deletes remove children by parent_entity_id only;
   legacy SEQUENCING_RUN entities often have no parent, survive, and
   MAP_FAIRE's materialize_legacy_experiment_runs
   (extraction/experiment_runs.py) rebuilds experiment + sample from the
   run's sample_accession fact. Moves are not affected: no
   shares_accession_with link points back to a moved-from study, none was
   created in the remap window.
2. Hubs keep sample/run-level chain identifiers. The run-2 cleanup only
   removed project identifiers. Human lung STUDY-f52316b7c62e holds
   14,573 sra_run, 14,287 sra_sample, 14,094 sra_experiment, 13,601
   biosample (sequence_accession_resolution), 4,074 biosample (ena), 3,290
   (ncbi_biosample); last added 2026-12-05. Catenovulum, Takifugu,
   Guillardia, sponge pyrosequencing hubs the same, last added Dec 5-6
   (one-pass discovery). A new DISCOVER_IDENTIFIERS on them refetches all.
Scale over the whole DB: scripts/explore/count_leaks.py (read-only):
resurrected samples/links per exclusion run, sample/run identifiers by
type and source.

**count_leaks.py result (snapshot, 2026-12-14).** Sample exclusions:
707,086 rows for 683,143 accessions. Resurrected: 24,021 samples.
| Exclusion | Run | Back |
|---|---|---|
| deleted | curation-2026-11-11 | 18,582 |
| deleted | rehome-2026-12-12 | 5,104 |
| unlinked | rehome-2026-12-12 | 636 |
| unlinked | curation-2026-11-11 | 429 |
So the 12-04 export (and the website) already carried ~18.6k samples the
November curation had removed.
Sample/run-level identifiers (type, source: rows, studies):
sra_run seq_resolution 937,799 / 3,302; sra_sample seq_resolution
842,258 / 3,773; sra_experiment seq_resolution 810,231 / 3,297;
biosample ena 375,413 / 6,770; biosample seq_resolution 151,678 / 433;
biosample ncbi_biosample 151,391 / 2,130; sra_submission seq_resolution
102,137 / 3,593; paper scans (europe_pmc_fulltext, local_pdf) 42,889 in
<=532 studies. Many of the chain-source rows are a study's own runs
(legitimate); the stray ones are those whose sample is not linked to the
study. Rule for the fix: keep a chain-source sample/run identifier on a
study only if an entity with that accession is linked to the study after
the relink; keep paper-scan identifiers (citations, reanalysis).

**Fix (2026-12-14, written; dry run on the snapshot before queuing).**
Code guard (identity/entity_linking.py): sample_excluded_from_study(study,
accession) = a curation_exclusions row (level sample; deleted, unlinked or
rehomed) for that pair; fact_touches_excluded_sample checks a candidate
fact's own sample and linked samples. Applied in: workflow/handlers.py
_persist_candidate_facts and the structured-adapter fact loop,
workflow/refresh_handlers.py fact loop (the fact is skipped entirely:
storing it without an entity would make a sample value study-wide), and
extraction/experiment_runs.py materialize_legacy_experiment_runs (a run
whose sample_accession is excluded is left alone). Other studies are not
affected. Tests: tests/unit/test_excluded_sample_guard.py (7; the 3
behaviour tests fail without the guard).
scripts/relink_samples.py (replaces rehome_samples.py for this): per sample
entity over all links. Owners = primary, non-paper holders not blocked
and not in cluster/relink/not_owners (mOTUs); citers = paper-scan holders
of the project or of the sample accession, plus kept reanalysis links.
Re-home only audit-foreign samples or samples whose home is blocked; all
others only lose links that are neither home, owner nor citer. Runs: by
parent (two levels) and legacy runs by their sample_accession/samp_name
fact. Facts move from the old home (else the first removed study holding
some) when the new home has none; relationships of the old home move.
Homes are set explicitly (apply_curation's unlink re-homed to
min(study_id), which is how SAMD00013511 drifted). Every statement uses
the entity index (`+study_id`; checked with EXPLAIN on all 50 statement
shapes). Plan mode is read-only (immutable). Tests:
tests/unit/test_relink_samples.py (5), plus an end-to-end run of
cluster/db_steps/relink_2026-12-15.sh and the MAP_FAIRE worker on the
test database: deleted samples stay deleted, moved runs get their
experiment rebuilt in the owner study.
Inputs: cluster/relink/true_projects_2026-12-14.csv (497,474 samples with
ENA projects, both audit caches), not_owners_2026-12-14.csv; after the dry
run: drop_projects_2026-12-14.csv and project_titles_2026-12-14.csv for
the projects with no owner.
Steps: relink_2026-12-15.sh (backup, pass 1, seeds, pass 2, emptied list,
remap at the front), snapshot_after_relink_2026-12-15.sh (MAP_FAIRE until
empty, copy to data/snapshots/fair_ocean_relink-2026-12-14.db).
Not done on purpose: the ~3M chain-source run/sample identifiers are not
bulk-deleted (most are a study's own); the relink removes the ones of each
sample and run it unlinks, and the tombstones stop refetching into those
studies. Flaky test: test_taxonomic_assay fails about 2 in 5 runs with or
without these changes.

**Dry run 1 on the snapshot (2026-12-14, 30 s).** 1,144,956 accessions in
scope, 491,137 sample entities (739,709 accessions with a tombstone).
ok 341,512; rehome 4,121; prune 8,935; tombstone 255; delete_tombstoned
1,601; delete_nonmarine 9,076; missing_owner 123,269 (2,356 projects).
Deletes checked: all foreign or not in the export (resurrected); no own
sample. Two rule errors found and fixed:
1. missing_owner: 106,549 of 123,269 were own samples whose home holds the
   project without the primary flag (paper scan, GOLD/ENA); the plan would
   have seeded ~2,000 duplicate studies. Now: not foreign + home holds the
   project in any form -> home is the owner, only wrong links go.
2. Links of studies holding the sample's own project through a non-chain
   source without the primary flag were cut (18S V9 Tara Pacific holds
   PRJEB107967 via ena). Now kept; only CHAIN_SOURCES holders
   (sequence_accession_resolution, ncbi_biosample) lose links. Same for the
   non-marine branch (no delete when such a holder exists). Re-homing still
   only to primary owners.
Checked moves: Metabarcoding European coastal -> GenomeTrakr (582) is right
(SAMN02389108's project PRJNA215355 is GenomeTrakr; FDA isolates; curation
will drop the study). Prunes: Tara Pacific papers (Integrative omics
framework 2,746, Porites host transcriptomics 1,153) lose chain links to
other Tara Pacific projects' samples; SSU primer coverage paper (632) and
the Rhizotypes GOLD hub (504) lose chain links.
Drop list for no-owner projects: ENA titles for all 2,356
(cluster/relink/project_titles_2026-12-14.csv, 2,328 with a title);
non-marine title class and no watery word in title or description ->
cluster/relink/drop_projects_2026-12-14.csv, 462 projects, 6,566 samples.
Watery list widened after eelgrass (PRJNA731931) and Acropora
(PRJNA639601) came out non-marine; all 462 read by hand: human/clinical,
food pathogens, soil, plant roots, goat feces, permafrost, JGI tree-root
and gut-fungus transcriptome series. 28 projects without an ENA title are
seeded, not dropped.

**Relink run (job 97027, 2026-12-14/15).** Steps in order:
rehome_fixup_2026-12-13 -> relink_2026-12-15 -> snapshot_after_relink_2026-12-15,
all done, none failed.
- Fixup pass 3: 5,108 non-marine samples deleted (202 projects); 93 moved;
  39 waiting for 26 seeds; 64 studies emptied.
- Relink pass 1 (live DB): ok 342,167; ok_home_holds 101,638; ok_unknown
  33,002; prune 8,376; prune_home_holds 2,991; rehome 4,091;
  delete_nonmarine 10,267; delete_tombstoned 1,507; tombstone 255;
  ok_citer_only 8; missing_owner 12,337 (724 projects). 15,802 samples
  changed, 45,041 run entities; links removed 21,657; deletes 11,774.
  delete_nonmarine is 5,104 lower than dry run 2 because the fixup deleted
  those samples first.
- Pass 2 (after seeds were discovered): rehome 11,522, prune 18, links
  removed 9,090, 0 deletes; missing_owner left 797 (478 projects).
- 1,175 affected studies; 51 left with no sample
  (data/audits/relink-2026-12-14/emptied_studies.csv). 41 are non-marine
  (human gut, soil, sludge, isolate genomes, food). The marine ones lost
  only side links; their samples stay with the project owner: Ocean
  Sampling Day paper and OSD study (ERP009703, 162), Tara Pacific
  sediment 16S (ERP189677 owned by another study, 219), Blanes Bay (3 ENA
  projects, 500), BATS and whale carcass (1 each), alpha-glucans paper
  (PRJNA230403, 499, moved to its new seed study), Montastraea cavernosa
  (PRJEB18062, 6, to its seed study). The OSD and alpha-glucans papers held
  those projects only through identifier chains, so they now export with
  no samples.
- Re-mapping: remap_all over 2,536 studies (388 components); 513
  MAP_FAIRE moved to the front. Snapshot step drained all 2,586 pending
  MAP_FAIRE (14:51 to 02:56 CST; one hub task took 5.5 h), 0 set aside;
  snapshot data/snapshots/fair_ocean_relink-2026-12-14.db (57.3 GB).

**Export faire_2026-12-relink (strict) vs the rehome export.**
| | rehome | relink |
|---|---|---|
| sampleMetadata rows | 623,739 | 661,068 |
| experimentRunMetadata rows | 568,307 | 608,662 |
| exported studies (study_access) | 21,389 | 21,719 |
| studies with samples | 11,912 | 13,081 |
| no_publication / no_fulltext / fulltext | 14,150 / 2,074 / 5,165 | 14,476 / 2,078 / 5,165 |
Samples: 14,682 gone, 52,011 new (discovery since 12-12, mostly ENA seed
studies), 36,863 with a changed study list. Gone: 10,271 relink deletes,
4,397 fixup deletes (12-12 drop list), 14 from STUDY-80f369f9beaf
(PRJNA627197, not explained yet). None of the 11,774 relink deletes is
exported (the exclusion guard held through MAP_FAIRE).

**Per-sample audit (data/audits/sample_audit_relink/).** own 498,740;
foreign 21,241 (rehome export: 50,798); unchecked 137,316; 284 studies
with a foreign sample (357). The audit judges a sample by the single
project_id each study exports and takes the first sorted study id as the
home, so it cannot see multi-project ownership. Foreign samples by what
the relink decided (foreign_classified.csv):
| Group | Samples |
|---|---|
| relink kept the home (home holds the project) | 19,293 |
| project still has no study (waiting for a seed) | 778 |
| not in the relink input (fetched after the 12-12 audit) | 530 |
| pruned, home kept, still flagged | 620 |
| rehomed, flagged (first sorted id is not the new home) | 20 |
Kept-home group by home type: GOLD studies 10,541 (148 studies, 4,399
projects: one BioProject per sample, real ownership); paper studies
6,466 (79 studies, about 129 projects); ENA project studies 2,286 (28
studies, 41 projects). Some paper homes look like reused data, not
the paper's own deposit: STUDY-1a54865d2803 (Endemic, cosmopolitan and
generalist taxa) holds PRJNA555783, 803 samples; STUDY-cc677681ca8f
(Nitrogen and phosphorus, own project PRJNA1062801) holds PRJNA248394
(2014), 677 samples. STUDY-504a57710a18 (GOLD, simulated communities from
a bacterial mixture, 514) is a mock community, for curation.
Next: diagnose_foreign_samples.py on the relink snapshot with
cluster/relink/foreign_after_relink_2026-12-15.csv (the 21,241 rows), to
see for each kept home whether it holds the project as primary and from
which source.

**Diagnostic on the relink snapshot (data/audits/foreign_diagnosis_2026-12-15,
classified.csv).** 21,241 samples, 10,131 projects, all found. Home =
entities.study_id (not the export's first sorted id).
| How the DB home holds the sample's project | Samples | Home studies |
|---|---|---|
| primary (gold 12,422; ena 8,017; mgnify 178) | 20,617 | 265 |
| nobody holds the project (new ENA seed studies, mostly untitled) | 508 | 11 |
| another study owns it, home does not | 45 | 3 |
| only non-owner holders | 37 | 12 |
| home holds it non-primary (repo 27, chain 5) or by paper only (2), no owner | 34 | 8 |
So 97% are correctly homed; the audit flagged them because it compares
one exported project_id per study. The paper cases were misreads too:
PRJNA555783 is owned (gold, primary) by STUDY-3cc322248486, which is the
DB home; the "Endemic, cosmopolitan" paper holds it by full-text scan and
only links. PRJNA248394 is owned by GOLD STUDY-ffec1a27448a; the
"Nitrogen and phosphorus" paper only cites it.
Left (624): 45 in the wrong study (Tara Pacific 16S 18, lipase
metagenomes 15, HEINCKE cruise HE431 12); 508 in new seed studies waiting
for discovery; about 71 in non-marine studies (Bombyx, Bacillus anthracis,
Toxoplasma, Cynoglossus) for curation. All go into one more relink pass
before the final export.

**Missing marker (target_gene), relink export.** All exported studies:
16,175 of 19,060 have none; studies with samples 11,197 of 12,646, but
9,357 of those have no publication (ENA seeds). Fulltext studies by
assay_type (missing / has):
| assay_type | missing | has |
|---|---|---|
| metabarcoding | 47 | 2,588 |
| assay_type missing | 247 | 137 |
| targeted | 33 | 36 |
| shotgun metagenomics | 469 | 8 |
| isolate or culture | 383 | 2 |
| metatranscriptomics | 89 | 1 |
Shotgun, isolate and metatranscriptome studies have no marker by design.
The real gaps: 47 metabarcoding and 33 targeted studies with full text,
and 247 with no assay_type at all.

**Will discovery undo the relink?** No for what was fixed: samples
curation or the relink took out of a study carry a curation_exclusions
record, and discovery, refresh and MAP_FAIRE skip them for that study
(guard checked before the job ran). Chain identifiers are no longer
resolved again (_NOT_RESOLVED_AGAIN_SOURCES). Still open for new studies:
handle_discover_identifiers resolves every BioProject a study holds,
including ones found by full-text scan; if no study owns that project yet,
its samples are created with the citing paper as home (first fetcher wins)
and stay there when the project's own study appears later. Citation
discovery (711,333 DISCOVER_CITING_STUDIES pending at the snapshot) adds
exactly such papers. The final relink pass catches these; it needs
true projects for the new samples (lookup) before it runs.

### A2m. Field audit: why marker, coordinates, location, environment and target fields are missing (2026-12-15)

Export faire_2026-12-relink (strict), 661,068 sample rows, 19,060 studies
in projectMetadata. Scratch outputs in data/audits/field_audit_2026-12-15/
(samples.txt, sample_kind.csv.gz, bare_samples.csv.gz, study_fields.csv).

**Sample fields (value / other / not applicable / missing).**
| Field | value | other | n/a | missing |
|---|---|---|---|---|
| decimalLatitude | 291,629 | 0 | 693 | 368,746 |
| geo_loc_name | 325,874 | 8,332 | 3,030 | 323,832 |
| env_broad_scale | 155,345 | 54,926 | 21,350 | 429,447 |
| env_medium | 184,486 | 134,444 | 27,606 | 314,532 |
By study access, missing coordinates: fulltext 70,739 of 260,353;
no_fulltext 40,805 of 61,695; no_publication 257,202 of 339,020. By
source, 267,637 of the missing coordinates are in studies added since
12-04 (ENA seeds).

**1. Bare samples (largest cause).** 222,853 samples have no filled
field at all (not even eventDate or geo_loc_name) and no unmapped source
attribute. 5,725 studies hold them; 5,633 of those are entirely bare
(median 1 sample, max 1,598). 4,910 of the 5,725 are ENA community seeds
(seed row has bioproject_accession and sra_study_accession). 200,268
have run rows (lib_id, seq_run_id) but no file names. Prefixes: SAMN
148,883, SAMEA 55,835, SAMD 14,348. By access: no_publication 186,173,
no_fulltext 35,026, fulltext 1,654. Not the 300-sample cap (3 partly-bare
studies stop at 300). Cause unknown from the export: BioSample attributes
were never fetched or never mapped. Diagnostic:
scripts/explore/diagnose_field_gaps.py on the relink snapshot.

**2. Sample types without the fields by nature.** Of samples with
attributes: isolates/strains 37,578 (86% no coordinates), organism tissue
32,748 (57%), MAGs/bins 14,971 (0.2%: they carry their source sample's
fields). CNCB GSA (SAMC) 22,360 samples: 0 source attributes (CNCB
BioSample attributes are never fetched; only paper-extracted fields).

**3. Mapping gaps (values present, not used).**
- Coordinates in unmapped keys: 3,150 samples ("latitude start" 2,574,
  "latitude end", "lat", "latitude and longitude", "lat-lon",
  "sampling event, start, latitude"). Alias table covers
  "sampling event, latitude, start" but not these spellings.
- geo_loc_name: 31,311 samples have coordinates and no geo_loc_name
  (could be derived from coordinates: country or sea). 69,548 have
  geo_loc_name and no coordinates (not fixable from data). 8,332 "other"
  (country names not matched). Unmapped keys with a location: 5,140
  (sd_location, sampling site, collection_location, "geographic location,
  country and/or sea" with commas; physical_specimen_location and
  birth_location are not sampling locations).
- env_medium "other": 134,444 rows, 11,196 distinct values (top 50 = 47%,
  top 200 = 69%, top 500 = 82%) in 2,591 studies. Top: water 17,370,
  mangrove wetland sediment 5,001, organic material feature 3,098, river
  surface water 2,376, coral 1,785, trench sediment 1,646, mucus 1,580,
  "2225" 1,340 (a number in the field), marine 1,232.
- env_broad_scale "other": 54,926 rows, 1,389 distinct (top 50 = 71%, top
  100 = 83%, top 200 = 93%) in 668 studies. Top: mangrove wetland 6,932,
  host-associated 3,091, aquatic 2,792, small lake biome 2,327, water,
  trench sediment, "15" 1,340, large lake biome, deep-sea sediment.
- Checked: these are not old ENVO labels (ENVO 2021-05, 2023-02, 2024-07
  label and exact-synonym tables match about 1,700 of 277,000 "other"
  tokens, nearly all "tissue" -> tissue paper and "sea water" -> ocean
  water in the wrong branch). They are free text and GOLD vocabulary.
  maps/envo_manual.csv has 19 rows. These rules run at export
  (scripts/faire_strict), so map changes need only a new export.
- Unmapped env keys on samples with the field missing: "environmental
  material label" 5,272, empo_3 943-1,392, "gold ecosystem
  classification" 5,698 (broad scale). "environment (biome)/(material)/
  (feature)" appear on about 20,000 samples, but those mostly have the
  field from another attribute.

**Study fields (full-text studies with samples, 2,408).**
| assay_type group | studies | target_gene | target_subfragment | primer seq | primer name |
|---|---|---|---|---|---|
| metabarcoding/targeted | 1,309 | 98% | 79% | 54% | 82% |
| assay_type missing | 277 | 44% | 36% | 30% | 41% |
| shotgun/isolate/other | 822 | 1% | 0% | 0% | 0% |
- target_gene missing in only 30 metabarcoding studies; subfragment
  missing in 249; primer sequence missing in 600, mostly where the name
  is known (515F 192 studies, 341F 62, 27F 53, 338F 36, 515f 35,
  TAReuk454FWD1 35, mlCOIintF 30, 515F-Y 24, ITS1F, MiFish-U, 1389F ...;
  "of", "and" parsed as names). A reviewed primer name -> sequence table
  would fill most.
- assay_type missing in 277 full-text studies: 44% have a target_gene
  (so metabarcoding), the rest need library_strategy (ENA AMPLICON vs WGS),
  which rules.py leaves unmapped on purpose.
- targetTaxonomicAssay: fill_summary counts 9,219 values (44.6%), but
  4,700 are BioSample organism names ("seawater metagenome", "marine
  metagenome", species such as "Porites lutea": extraction/
  taxonomic_assay.py copies each sample's organism, by design) and 2,012
  are the literal "not found". Real taxon values: 2,507 studies.
- Across all exported studies most fields are missing because 9,357 of
  the studies with samples are ENA seeds with no paper.

Next: diagnose_field_gaps.py on the relink snapshot (bare samples, gap
studies' study-level facts and library_strategy).

### A2n. Field fixes from the audit (2026-12-15)

User decisions (2026-12-15): fetch CNCB BioSample attributes; mark
isolates, strains, tissues etc. so figures and the website can say why a
field is missing; map every unmapped value that can be mapped (the rest
stays `other:`, never missing); fill primer sequences from a name table
taken from our own corpus; assay_type from target_gene, then from ENA
library strategy; remove `not found` from targetTaxonomicAssay.

**CNCB.** Cause: the seed crawler fetched BioSample pages without
Accept-Language, NGDC answered in Chinese (样本属性, 经纬度 ...), and the
English aliases matched nothing; the first attribute also sat on the
"Attributes" header row and was lost. With `Accept-Language: en-US,en`
the page is English; checked on 6 samples (thermokarst sediment, Ningbo
rearing water, Tsinghua saline wastewater; also non-marine ones: human
CSF, gut, mangrove-plant roots, which curation will drop once their
metadata is in). New scripts/cncb_biosample_attributes.py: `fetch`
(snapshot opened immutable, 1 page/s, resumable, keeps attributes,
sample type, organism, description; never the submitter row, which holds
a person's email) and `load` (RawFacts on the SAMC entity under its home
study, NCBI attribute names: lat_lon, geo_loc_name, collection_date,
env_biome/feature/material, isolation_source, depth, elev, tissue,
strain, cncb_sample_type ...; idempotent). Cluster: run_cncb_biosample_
fetch.sbatch (service, beside discovery), then db step
cncb_biosample_load_2026-12-15.sh (load, remap_all of the affected
studies, MAP_FAIRE to the front). Crawler fixed too (header, last two
cells of a row). Tested: 3 live pages -> 26 facts, re-run skips all.

**Strict step (export time, no reprocessing).** New rules, documented in
correct_to_faire.md: R19p (ENVO pattern map, maps/envo_patterns.csv),
R26 (fill from source_unmapped), R27 (primer from name), R28 (assay_type),
R03 additions (not found, na, none ...), sample kind (x_sample_kind in
extras_sampleMetadata, sample_kinds.csv; fill_summary.py splits missing by
kind). Exporter: new project column x_library_strategy ("AMPLICON/
METAGENOMIC (120) | WGS/METAGENOMIC (3)", runs per study, query kept on
the study_id index). Mapping: 17 attribute aliases added to rules.py
(latitude start, Latitude and longitude, environment (biome) ...).

ENVO pattern coverage of the "other" values in the relink export:
| Column | distinct values | mapped | cells | mapped cells |
|---|---|---|---|---|
| env_medium | 11,182 | 3,898 | 137,218 | 81,971 (60%) |
| env_broad_scale | 1,383 | 597 | 55,485 | 41,333 (74%) |
| env_local_scale | 1,876 | 654 | 84,011 | 49,808 (59%) |
Review list: cluster/field_audit/envo_pattern_review_2026-12-15.csv. Left
as other: host material (coral, sponge, tissue, gut, fin), lab and
culture text, single-cell notes, placeholders now missing. Checked and
fixed while building: plurals (sediments), rule order (Mercer subglacial
lake sediment had gone to lake water; mats from a soda lake to lake
water), a culture-medium recipe that matched "blood", "deep subsurface
water" (not seawater), "watershed" (not river), "hydrothermal sediment"
(not necessarily marine). Old ENVO releases checked first (2021-05,
2023-02, 2024-07): they explain almost none of the other values.

Primer table (maps/primer_sequences.csv, from the relink export): 821
names; 230 pass ">= 2 studies and >= 60%"; with ">= 1.5x the runner-up"
806R (153 vs 50), 341F (84 vs 35), 338F, 27F also pass. 515F does not
(81 Caporaso GTGCCAGCMGCCGCGGTAA vs 67 Parada GTGYCAGCMGCCGCGGTAA):
left missing pending a decision.

Test run (strict step on a rebuilt pre-strict copy of the relink export:
originals from extras, source_unmapped put back; experiment table as is;
no x_library_strategy yet, so R28b did nothing):
| Field | value before -> after | other before -> after | missing before -> after |
|---|---|---|---|
| decimalLatitude | 291,629 -> 294,613 | 0 -> 0 | 368,746 -> 365,762 |
| env_broad_scale | 155,345 -> 200,943 | 54,926 -> 15,261 | 429,447 -> 423,519 |
| env_local_scale | 113,213 -> 160,519 | 82,829 -> 34,781 | 440,741 -> 441,483 |
| env_medium | 184,486 -> 265,139 | 134,444 -> 59,565 | 314,532 -> 308,775 |
| assay_type | 4,193 -> 4,274 | 1,033 -> 1,033 | 15,460 -> 15,379 |
| targetTaxonomicAssay | 9,219 -> 7,205 | | 11,467 -> 13,481 |
| pcr_primer_forward | 1,957 -> 2,414 | | 18,729 -> 18,272 |
| pcr_primer_reverse | 1,985 -> 2,746 | | 18,701 -> 17,940 |
(geo_loc_name and the local-scale missing count move a little only
because the rebuilt copy lost some original "not applicable" values;
target_gene differences in that run come from the rebuild joining extras
per study, not per row.)
Sample kinds: environmental 280,625; no source metadata 249,502 (includes
the 22,360 CNCB samples until their fetch is loaded); host-associated
41,844; isolate or strain 37,449; organism or tissue 35,251; single-cell
genome 12,760; control 1,852; MAG or bin 1,785. Missing coordinates by
kind: no source metadata 249,502, environmental 59,262, isolate 32,164,
organism/tissue 19,231, host-associated 5,597.

Decided 2026-12-15 (user): bare "515F" = Caporaso sequence
(maps/primer_overrides.csv; 224 cells); targetTaxonomicAssay gets a
clearly marked default from the marker (R29); CNCB crawler uses a generic
client name (no contact address; CNCB does not require one, the code runs
the same). Test run: R29a dropped 6,205 "... metagenome" names, R29b
cleared 755 values in non-PCR studies, R29c set 1,862 defaults (Bacteria |
Archaea 823, Eukaryota 378, Fungi 195, Vertebrata 188, Metazoa 158);
targetTaxonomicAssay: 4,855 value, 1,123 missing, 14,708 empty (non-PCR).

### A2o. Depth and broad/local scale audit and fixes (2026-12-15)

Test run of the strict step (rebuilt pre-strict copy, as in A2n).
Data scripts: scratchpad depth_audit.py, env_audit.py; rows in
data/audits/field_audit_2026-12-15/depth_rows.csv.gz.

**Depth (minimumDepthInMeters / maximumDepthInMeters, FAIRe "R").**
202,950 of 661,068 samples have a depth. Missing by kind: no source
metadata 249,502; environmental 113,282; isolate or strain 33,522;
organism or tissue 24,886; host-associated 21,908; single-cell genome
12,715; control 1,186; MAG 1,117. Environmental + host-associated missing
by medium: water 39,267; unmapped medium 28,244; medium missing 23,997;
sediment 18,164; other terms 16,667. Water samples without depth: 478 say
"surface" in medium/local/label, 348 give a number or DCM, 38,441 give no
hint, so "surface" is not assumed. 3,043 of 4,914 environmental/host
studies have no depth on any sample; the papers' env-var text mentions
depth for only 2,760 samples (47 studies), so filling those needs a new
paper extraction pass for sampling depth. Unmapped depth names:
sd_depth_m 1,630, depth_sample 381, sampling depth 102, depth_metre 110
(sediment depth, depth_cmbsf, height/elevation names left alone).
Fixes (R30, correct_to_faire.md): a) unmapped depth names 2,233 samples;
b) not applicable for isolates and organism/tissue 58,503; c) surface
wording -> 0 m, marked, 3,937 samples.

**Broad scale.** Missing 423,519 (no source metadata 249,502;
environmental 120,528; organism/tissue 28,063; isolate 14,531;
host-associated 10,724). Non-standard: 36,848 samples carry an ENVO term
outside the biome class (coral reef 6,900; ocean 4,217; marine sediment
2,901; seawater 2,789; coastal sea water 1,799; freshwater ecosystem
1,197; lake 977; sediment 963 ...), 14,501 "other" (Host-associated 3,091,
"15" 1,340, Free-living 1,045, subsurface 988, enrichment culture
biofilms, mock, Control ...). Environmental/host samples missing broad
scale: 131,252, of which the medium is seawater 14,710, marine sediment
8,031, sediment 4,739, lake water 3,699, river water 3,175, deep marine
sediment 2,670. 1,865 of 4,914 environmental/host studies have no broad
scale on any sample. Fixes: R31 feature/material -> biome 26,339 samples
(marine biome 10,465, marine coral reef biome 6,900, marine benthic biome
3,804, freshwater biome 2,027, freshwater lake biome 1,345 ...); R32
marked default from the medium 36,473 (marine biome 15,971, marine benthic
biome 10,717, freshwater lake biome 5,275, freshwater river biome 3,529
...). Map: maps/envo_level_maps.csv.

**Local scale.** Missing 441,483 (environmental/host 147,094; 18,527 of
those have a broad scale). In FAIRe's layer class 53,729; ENVO outside it
108,942 (ocean 5,687, coral reef 4,841, marine sediment 4,501, mudflat
4,229, intertidal zone 3,779, stream 3,668, freshwater lake 3,129, estuary
3,083, mangrove swamp 2,891, coastal sea water 2,775, marine coral reef
biome 2,655, research facility 2,637, marine pelagic biome 2,361 ...);
other 32,629 (animal-associated habitat 9,552, Animal corpus 1,389,
"1000005" 1,340, microbial community [PCO] 1,310, Animal (saline) 1,154
...). Left as is: the features are valid ENVO terms; mapping them to
layers would lose information. Possible later: biomes and materials given
as local scale (marine coral reef biome, marine pelagic biome, ocean
water, coastal sea water, marine sediment) -> features.

### A2p. Unmapped studies, study curation, broad/local fixes (2026-12-15)

**Field-gaps diagnostic back (data/audits/field_gaps_2026-12-15,
diagnose_field_gaps.py on the relink snapshot).** The 222,853 exported
samples with no metadata at all: 217,235 in studies whose
DISCOVER_IDENTIFIERS completed and which have BioSample facts on their
samples (Palmer LTER 39,635 sample facts), but no MAP_FAIRE task ever;
3,817 in studies whose discovery went to manual review; 728 waiting for
discovery; 312 cancelled; 49 with no sample facts at all. CNCB
identifiers: 462. Cause: MAP_FAIRE is queued only when a study's
connected component settles (settle_handlers.py); a component with any
member still discovering is re-polled every 5 min up to 100 times, then
marked stalled, and a stalled component never got MAP_FAIRE (the gap
correct_to_faire.md noted in November). Fixes: _mark_stalled now queues
MAP_FAIRE for every member with facts (test: test_stalled_component_is_
still_mapped fails without it); db step map_unmapped_2026-12-15.sh queues
MAP_FAIRE (remap_all.py --studies, front of the queue) for every
non-merged study with facts, no completed/waiting MAP_FAIRE and no
discovery in flight; snapshot_after_map_unmapped_2026-12-15.sh copies the
database to data/snapshots/fair_ocean_mapped-2026-12-15.db after
MAP_FAIRE drains. Several large ones are not marine (MalariaGEN, bovine
milk, Phaseolus, Mycobacterium, PulseNet Vibrio): curation removes them
once they have metadata.

**Depth from papers.** The LLM extraction already searched full text for
sampling depth (faire_fields.py "depth": below water/sediment/soil
surface, surface sediment, top 2 cm, depth ranges), so a stated depth is
likely already in. Environmental/host samples with metadata but no depth
(test run): 129,412 in 2,629 studies; top 20 studies 30,716, top 50
46,872, top 100 63,054 (49%). Not filled from titles; table of the
largest: data/audits/field_audit_2026-12-15/study_depth_broad_gaps.csv
(titles of 29 untitled studies from the ENA portal API).

**Broad scale, largest studies (R33).** Missing broad scale for
environmental/host samples with metadata: 94,784 in 1,592 studies; top 100
hold 56,153 (59%). Read the top ~140 by title: 57 got a biome in
maps/study_env_curation.csv (Tara Pacific, hydrothermal vents, Challenger
Deep, CalCOFI, Great Lakes, reservoirs, corals, nudibranchs ...);
non-marine ones (rumen, ant and bird gut, human feces, insects,
angiosperms, C. difficile, drinking water) and mixed or unclear ones
(8,000 MAGs from public metagenomes, Fish microbiota 101, DIVA, filter
pore size, untitled HOLOB) left empty.

**Test run totals (rules R30-R33, samples):** R30a 2,233; R30b 58,503;
R30c 3,937; R31 feature/material -> biome 30,855; R31b local biome or
material -> feature 28,778; R32 default from medium 36,473; R32b other:
sample kind 43,153; R33 study curation 32,368. Broad scale after: ENVO in
the biome class 231,451; outside it 6,725 (sediment 963, hot spring 635,
surface water 564, wetland ecosystem 537, environmental material 441 ...);
other 57,654 (incl. the 43,153 other: kind); missing 344,388.

### A2q. Non-marine studies out before mapping; method fields (2026-12-15)

**User decisions:** remove obvious non-marine studies now (no time on
their metadata; large ones take hours to map), making sure no sample is
left linked to the wrong study; never spend time on medical or clearly
non-water studies again.

**Drop list** (curation/drop_studies_2026-12-15.csv, 97 studies, each with
its reason). Read by hand: the top 400 never-mapped studies by fact count
(58% of their facts), a keyword screen of all 5,725 (127 flagged with no
water word), and the largest studies from the A2p gap tables. Dropped:
crops and trees (Phaseolus, Brassica, Quercus, Carya, Panicum, banana,
Cornus, Picea, wheatgrass, Citrus, rice), clinical and food surveillance
(MalariaGEN, Mycobacterium abscessus, PulseNet Vibrio, GenomeTrakr FSIS,
E. coli MLST, KPC Enterobacter, C. difficile, GRDI-AMR2), human (skin,
cervico-vaginal, feces, undernutrition model, dental calculus), farm and
lab animals (bovine milk, rumen, feedlot, manure, mice), insects (1KITE x7,
ants, tick virome, silkworm), birds (great tit, B10K), soil, permafrost,
air, wastewater and bioreactors, fractured-shale fluids, acid mine
drainage, drinking water, terrestrial hot spring, plant-root and
mycorrhizal fungi (incl. the Rhizotypes GOLD hub), kefir and probiotics.
Kept: marine animal hosts (fish guts, corals, dolphins, turtles,
oysters), freshwater studies, mixed programmes (Australian Microbiome) and
anything unclear.
scripts/drop_studies.py (dry run by default): not_relevant, waiting tasks
cancelled, and every sample also linked to a kept study moved off the
dropped one with relink_samples.apply_plan (re-homed to a kept study if
the dropped one was home; link removed; facts, runs, relationships moved;
curation_exclusions rehomed/unlinked, so discovery never links it back).
Samples linked only to dropped studies stay (never exported). Tested on
the relink test database: 3 shared samples re-homed with their facts, the
unshared one left. Code: handle_map_faire returns at once for a
not_relevant study (test_map_faire_skips_not_relevant.py); remap_all.py and
map_unmapped_2026-12-15.sh skip not_relevant studies, so a dropped study is
not mapped through a linked component either. Db step
drop_nonmarine_studies_2026-12-15.sh runs before map_unmapped (name order).

**PI questions: why storage duration, storage solution, lysis and volume
are mostly "reported, not standard" (relink export, sample rows).**
- samp_store_dur: value 1,510, other 61,425, missing 597,837. FAIRe wants
  an ISO 8601 duration (P4W, PT48H); papers write "until DNA extraction"
  (18,727), "until nucleic acid extraction" (11,729), "until further
  processing" (5,503) ... These say when storage ended, not how long it
  lasted, so they stay other: the honest answer is that papers rarely give
  a duration. Real durations are converted (R18: 1,502 cells).
- samp_store_sol: FAIRe's list is only ethanol, sodium acetate, longmire,
  lysis buffer, none. RNAlater (10,490), DNA/RNA Shield (~2,700 in several
  spellings), glycerol/TE buffers, formalin, PBS are not in it, so they are
  correctly "other: ..."; spellings now unified.
- nucl_acid_ext_lysis: FAIRe wants the lysis type (physical, chemical,
  enzymatic, thermal, osmotic); papers give the method ("bead beating
  (TissueLyser II)", "phenol chloroform", "lysozyme; proteinase K and SDS").
  Fixed with R34: value 8,071 -> 50,133, other 47,076 -> 5,014.
- samp_vol_we_dna_ext: value 86,562, other 31,282: the other cells are
  several values in one cell ("20 mg | 5 g"), approximate or bounded
  values (">=10 g", "approximately 5 g") or a different unit from the unit
  column (6,936 single "N unit" values whose unit column disagrees, e.g.
  "1 L" with unit µL): not converted without guessing.
Other wins (test run): nucl_acid_ext_sep 76,203 -> 83,624; filter_material
33,049 -> 47,130 (Supor and Sterivex-GP = PES; PVDF not in FAIRe's list);
filter_diameter 9,189 -> 14,774; samp_store_temp 122,139 -> 126,409.
Not fixable deterministically: pool_dna_num (34,666 other, all pasted
method sentences: the extraction put prose in an integer field),
concentration (22,956 other: mass per reaction, ranges, "≤2 ng/µl"),
samp_size (9,718: "10 L of water"-style text with mixed units).

**2026-12-16 status.** CNCB fetch (job finished Dec 16 09:28, ~18 h):
34,024 pages status 200 (33,954 with attributes; sample types:
metagenome/environmental 15,486, MIMS environmental 12,659, none 4,441,
model organism or animal 2,758, microbe 1,169, plant 981, clinical or
host-associated pathogen 584, food/other pathogen 174, virus 103, human 40);
failed 4,371 (429 rate limit 3,264, 503 1,096, connection 11). The fetch
treated failed pages as done and did not retry a 429: fixed (resume skips
only status 200; 429/5xx wait Retry-After or 30 s x attempt, up to 6
tries; tested). Re-submit run_cncb_biosample_fetch.sbatch for the ~4,400
left, then queue the load step again (idempotent).
MG-RAST: the load step ran (done/mgrast_load_2026-12-09.sh) but no MG-RAST
study is in the relink export: MG-RAST-only studies have no discovery task,
so no settle check and no MAP_FAIRE. In the field-gaps sample, 51 of 3,000
sample-less rows carry mgrast_enrichment_join facts (~3,800 samples, the
3,791 loaded). map_unmapped_2026-12-15.sh maps them (facts, no MAP_FAIRE,
no discovery in flight).
Sample cap: MAX_SAMPLES_PER_PROJECT is 300 (sources/ncbi.py), not 200.
fill_capped_projects.py ran once (Nov, after curation) for the kept
projects; studies discovered since are capped again with no automatic
fill. Of 3,000 sample-less rows, 2,637 have BioSample facts (only mapping
missing) and 312 have none (past-cap candidates, ~23,000 if representative).
Re-run the fill (dry run first; it skips not_relevant studies, merged
studies, curated-out projects and non-marine samples) after the mapped
export shows which marine projects are still short.

### A2r. Screen of every study still costing time; second drop list (2026-12-16)

User: make sure effort goes only to marine/freshwater: MG-RAST, CNCB and
the discovery tail may hold large medical studies; the 97-study list only
covered never-mapped studies with exported samples. scripts/explore/
screen_studies.py on the relink snapshot (+ CNCB pages): every non-merged,
not-yet-not_relevant study waiting for discovery, in the mapping backlog,
with CNCB/MG-RAST data, or with >= 300 samples: 14,284 studies, 564,172
home samples (6,579 waiting for discovery, 9,586 unmapped, 1,706
CNCB/MG-RAST). Samples classified with marine_audit.categorize (organism,
else host, else isolation source; CNCB sample type).
| Samples say | Studies | Samples |
|---|---|---|
| mostly marine/freshwater (>= 50%) | 5,595 | 385,090 |
| mixed (10-50%) | 62 | 13,059 |
| non-marine (< 10%) | 696 | 59,593 |
| no classified samples (mostly waiting for discovery) | 7,931 | 106,430 |
The categories alone mislead: "Charting the complexity of the marine
microbiome through single cell genomics" (12,715) came out medical,
seagrass studies terrestrial ("plant metagenome"), fish guts other_host.
Decisions (curation/drop_studies_2026-12-16.csv, 707 studies, 23,502
samples, each with its reason; the 12-15 list's studies left out):
A) non-marine samples, dominant medical/terrestrial/engineered, no water
word in title or description: 291, minus 32 kept by hand (Linnaeus
Microbial Observatory, Spartina, Thalassia, Posidonia, halophytes,
mangrove genomes, Saccharina, Ulva, Gracilaria, Nitzschia, penguin/skua,
seagull and shorebird feces, crab shell disease, Kogia oral, bluefin tuna,
puffer virus, manganese nodules, microbialites, Vibrio parahaemolyticus
genomes, a few unclear). B) 44 picked by hand from the 405 with a
marine-sounding title or other_host samples (human, mouse, farm animals,
land plants, soils, ticks, beetles, clinical isolates, lab models; fish,
shellfish, coral, seagrass and marine-mammal studies kept). C) no sample
evidence: 463 titles with a non-marine word and no water word, minus 7
kept (salmon gill infection, Penaeus intestines, Alteromonas/
Prochlorococcus, beach meiofauna, fish parasite, tadpoles, one unclear).
2,288 no-evidence studies with neutral titles (41,872 samples) left for
now. Db step drop_nonmarine_studies_2026-12-16.sh (same tested script).

**CPU work off the service node (2026-12-16).** The discovery job (service
= DTN, 16 GB, 4 CPUs) ran the MAP_FAIRE drain inside its snapshot step
without the 2026-12-02 speed fixes (16 GB SQLite cache, primer library
built once), which only run_remap.sbatch (morrill, 64 GB) set: likely why
the last snapshot step took over a day. Lustre locks are per node, so the
two jobs can never overlap. New: worker --skip-task-type (repeatable);
run_discovery.sbatch skips MAP_FAIRE by default (DISCOVERY_SKIP_TYPES=""
to undo) and takes STEPS_ONLY=1 (internet db steps, then exit, no
successor); cluster/run_offline_steps.sbatch (morrill, 64 GB, cache and
primer fixes; job name faire_remap so discovery refuses beside it, and it
refuses beside a running discovery) runs data/db_steps/offline_pending/,
drains MAP_FAIRE, copies a snapshot (SNAPSHOT_LABEL) and restarts
discovery (RESTART_DISCOVERY=1, CHAIN_INDEX=2). Dry runs removed from the
drop, CNCB load and cap-fill steps (user decision: backups and the
snapshot audit are the check).

### A2s. Audit of the mapped export (2026-12-19)

Offline job 98569 hit the 48 h limit at 10,150 MAP_FAIRE done; 99798
released 1 stale claim, mapped the last 136, copied
data/snapshots/fair_ocean_mapped-2026-12-16.db (61.4 GB) and restarted
discovery (99805). Export faire_2026-12-mapped_strict
(mapped_check_2026-12-17.tgz). Aside: a mode=ro&immutable=1 read of the
live DB during the job said "malformed": immutable ignores the rollback
journal of a file being written; not damage.

**Totals (relink export → mapped export).** Studies 19,060 → 18,359;
distinct samples 661,068 → 751,039; library rows 608,662 → 771,385;
samples with a library 487,667 → 583,482; sample kind "no source
metadata" about 222,000 → 35,199. Kinds: environmental 518,730,
host-associated 79,838, organism or tissue 52,247, isolate or strain
40,970, no source metadata 35,199, single-cell genome 12,760, MAG or bin
8,741, control 2,554. Of the 804 dropped studies (12-15 + 12-16 lists)
none is exported and no sample row sits under one; 6,600 of their samples
are still exported under kept studies (moved, as designed). 24 other
studies are gone; all merges (their samples exported elsewhere). 125 new
studies (13,303 samples), largest PRJNA385736 Phaeocystis fronts (5,073).

**Why more samples than libraries.** 177,490 of 661,068 relink samples had
no library row: assembled-genome BioSamples (MAG, SAG, isolate genomes; no
reads of their own: GCM 10K 17,030, PRJEB33281 SAGs 12,414, Gulf of Maine
SAGs 7,518, PRJNA821212 3,635), CNCB SAMC samples (22,360; runs are in GSA,
we fetch only SRA/ENA runs), the 300-sample/500-run cap (13,003), and
97,015 in studies where only part of the samples have runs.

**Fill (pct present, relink → mapped).** lat/lon 44.1 → 74.9;
geo_loc_name 50.6 → 82.0; eventDate 54.0 → 87.0; env_broad_scale 31.8 →
76.2; env_local_scale 29.7 → 48.9; env_medium 48.3 → 80.1; depth 30.6 →
46.3 (+73,446 not applicable); assay_type 25.3 → 74.4; platform 41.0 →
79.5; lib_layout 54.1 → 93.4; lysis standard values 8,082 → 56,935.
targetTaxonomicAssay 9,219 → 4,906 values: junk ("not found",
"...metagenome") removed and non-PCR studies left empty; 4,155
metabarcoding studies (337,047 samples; 3,299 without a publication) have
no marker. 670 of those wrote bare "16S rRNA": new rule R36
(correct_to_faire.md) resolves 755 studies / 59,878 samples to SSU
prokaryote when a V region or prokaryote primer confirms it. Sample kind
missed MIMAG spellings and "derived from ... metagenomic assembly":
about 25,600 MAG samples were environmental; fixed (correct_to_faire.md,
Sample kind). Both take effect at the next export.

**Sample-to-study audit** (sample_project_audit.py, data/audits/
sample_audit_mapped): own 580,565, foreign 26,040 (relink: 21,241), unchecked
144,434; 308 studies with a foreign sample, 33 of them new. As before
mostly multi-project papers whose extra projects are not recorded.

**Title screen** (scripts/explore/export_titles.py: ENA titles for all
14,532 accessions; data/audits/mapped_check_2026-12-19/). The 12-16 screen
missed studies that hold no home samples (hubs) and studies already
mapped. 2,830 studies (187,151 samples) have no aquatic word in the ENA
title; most are marine with terse titles. Hand review of keyword hits
(nonmarine_candidates.csv, 298 studies) and the large unscreened ones:
- Non-marine, dropped: curation/drop_studies_2026-12-19.csv, 102 studies,
  39,321 sample rows, 35,117 samples leave the export (largest: GCM 10K
  CGMCC 17,423 type strains, KCTC 1,433; then crop, tree and animal
  genomics, human and lab-mammal studies, lab strains, soil, clothes,
  spacecraft, GenomeTrakr). Samples also held by kept studies stay with
  them (drop_studies.py). Checked: the samples that leave with an aquatic
  env value are lab controls (sterile water), flower nectar, salamander
  skin, KCTC seawater type strains. Kept out of the list: STUDY-bdef8e4adf51
  ("peanut" accession, 393 freshwater sediment samples only here: hub) and
  STUDY-0e59eefa1e8d (Rifle aquifer groundwater). Db step
  drop_nonmarine_studies_2026-12-19.sh.
- JGI GOLD hubs (A2j) are still here: the GOLD study name, the project
  accession and the samples disagree. STUDY-c284867d8519 is GOLD "Sponge
  CO2 seep, PNG" with PRJEB19677 (infant NEC faeces) and holds 7,998
  samples, 7,975 also under the Parks 2017 (PRJNA348753) and 3,087-MAG
  (PRJNA417962) reanalyses. STUDY-f52316b7c62e (GOLD "Human lung", ENA
  Jomon genomes) and STUDY-6c38e5514f35 (Anglo-Saxon genomes) both hold
  the same 382 eulachon fin samples of the Thaleichthys RAD study.
  STUDY-983180d4a65a (PRJDA42805, B. anthracis) holds 2,057 marine
  samples, 1,938 also under metaPR2 / PRJDB2125 studies. GOLD study and
  ENA title share no word for 330 of 1,047 GOLD studies (52,193 sample
  rows), but many are just different wording. Non-marine hubs are in the
  drop list; marine-titled hubs need a per-study unlink (not automatic:
  54,379 sample links sit under a study that is not the sample's own
  project while the owner also holds it, in 256 studies, and most are
  legitimate reanalysis papers such as metaPR2 and Arctic picoeukaryotes;
  stray_links.csv).
- Flagged 12-16: STUDY-00664113 (UCSD fish microbiome, 1,841 fish gut,
  mucus and seawater) and STUDY-f1e67864 (151 European water/sediment
  samples) look right now.

### A2t. Hand review of the largest hubs; unlink list (2026-12-19)

User: build the unlink list for the largest GOLD hubs, by hand. Per hub
(scratch script, output data/audits/mapped_check_2026-12-19/
hub_review_rows.csv) every sample it holds is put in one class: gold_own
(GOLD lists the BioSample for the study, matched by GOLD study name in
gold_sharded.sqlite), project_own (its ENA project is the hub's),
stray_owner_has_it (the study owning its project also holds it),
shared_no_owner, alone_foreign, alone_unknown_project. Only the
stray_owner_has_it class can be unlinked without a sample losing its
study. A recurring block: about 730 "particulate matter" and 90 saline
water Tara Oceans samples sit on many unrelated records.
Reviewed 29 hubs (87 GOLD-sourced studies hold 19,293 stray links; the
largest non-GOLD ones too). Decisions:
- Unlink (18 hubs, curation/hub_unlinks_2026-12-19.csv, 23,030 links):
  GOLD sponge PNG record c284867d8519 (7,923 Parks 2017 / 3,087-MAG
  samples); 1a54865d2803 coastal microbiome paper (1,317 Tara; its 2,688
  CalCOFI NCOG links kept); e72e01dfd02a, a duplicate of Fish microbiota
  101 (STUDY-2e784c75b0d4) under a Malawi-pond accession (2,055); metaPR2
  database paper 41539d1b6403 (1,927); untitled 983180d4a65a (B. anthracis
  accession, 1,364), 8b2ea4c901d1 (PRJDB2125, 1,169) and 05ff03e73e31 (no
  accession, 826); EBI Metagenomics 2017 paper 55a737368fb0 (1,134);
  dinoflagellate core paper ca41a115771e (926); GOLD Flavobacteriaceae
  genome da5b0d0ca73a (847); GOLD North Sea / bog-lake d1d118b648de
  (844); GOLD Tara Polar Circle 32d77cb82530 (833 non-polar); Puerto Rico
  coral skims ad4f72143289 (584 Gulf of Mexico seawater); GOLD world
  water/soil record 7a648cd71575 (418 Antarctic); mOTUs paper 4302ccc56ad6
  (350); BC watersheds cdef8784d2fb (293 Maryland ponds); snail/peanut
  bdef8e4adf51 (126); Lake Zurich/Amadorio bd4ab1cfad41 (94 Rimov).
- Kept as legitimate reuse: Red Sea coral atlas (meta-analysis), primer
  coverage paper (global ocean metagenomes), Diplonemids (Tara V9), Tara
  Pacific Pocillopora, eDNAbyss projects, Monterey Bay AOA, SCOPE
  metatranscriptomes, CalCOFI NCOG (3cc322248486), Delmont N-fixers
  (Tara metagenomes), subseafloor compilation 08922796bbdd.
- Dropped: a6b5841a4cb9 (GOLD "baked cookie" record / peanut and
  chickpea SNPs), added to drop_studies_2026-12-19.csv (103 studies).
- Left for later: samples that only the hub holds (alone_*: e.g. 2,273
  Rimov samples under bd4ab1cfad41, 2,068 Malawi/fish samples under
  e72e01dfd02a, 606 under mOTUs) need their own study; unlinking would
  orphan them.
scripts/unlink_hub_samples.py applies it (tests/unit/
test_unlink_hub_samples.py): per link, skips when the hub's paper text
names the sample or its project, or when no other kept study holds the
sample; otherwise relink_samples.apply_plan (re-home if the hub was home,
exclusion records). Db step hub_unlinks_2026-12-19.sh, after the drop step.

### W2. Program or expedition filter on the website (2026-12-12)

PI request: list the expedition, cruise or sampling program in the map
and table filter. FAIRe v1.0.2 has no such field; the NOAA FAIRe variant
has expedition_id and expeditionName.
`scripts/site/study_programs.py STRICT_DIR` writes
data/audits/study_programs.csv, using two sources:
1. Marine Microbial Observatories catalogue (microbial-observatories.org,
   PI suggestion). Reduced copy in reference/microbial_observatories/
   (revision d101525, CC BY 4.0, contacts left out): 85 time series, 14
   expeditions, 34 coordination networks, with BioProjects and sample
   accessions. Matched on samp_name / materialSampleID and project_id.
   Expeditions with any match: 7 of 14 (bioGEOTRACES 684 of 684 samples,
   Bio-GO-SHIP 971 of 1,282, GOS 129 of 129, Malaspina 81 of 81,
   MOSAiC 103 of 137, OSD 162 of 214, Tara 460 of 564). Not in the export:
   ACE, AMT, EXPORTS, NAAMES, Nansen Legacy, WCOA, Western Arctic 2019.
   Time series with any match: 23 of 85. Networks: 2 of 34.
2. Hand-written name patterns (about 45) on the title, study_factor and
   internal_expedition_id. The last is used only for the sample's home
   study; a shared sample's text had tagged a forest soil study as IODP.
   Acronyms only where they cannot be ordinary words (HOT only as HOT-nnn,
   AMT with a cruise number). Place names alone do not count.

Result:
- 124 of 7,605 studies have a program. Top: Tara 24, MOSAiC 20 (JGI
  registers one study per sample), IODP 11, Polarstern 9, BBMO 8, BATS 8,
  OSD 6, HOT 5.
- 143 have a short cruise text as reported (for example SR2111, KM1920,
  AT18-2), filtered to cruise-like strings.

Site (artifact version 6):
- "Program or expedition" filter, including "Any named program".
- Program shown under the study title.
- Detail fields "Program or expedition" and "Cruise or expedition, as
  reported".
- Search covers programs and cruise text.
- A note on the page credits the catalogue.
- build_site_data.py takes --programs (default
  data/audits/study_programs.csv).

### M2. Data reuse map (2026-12-12)

The user asked whether the "how many studies use these samples" map was
ever built. It was not; B6 lists it as an idea. The paused citation
expansion (PubMed papers linked to each BioProject or BioSample through
NCBI) is one route. A cheaper one was already on disk: Europe PMC's
text-mined accession file, data/seed_discovery/europepmc_bulk/accessions/
bioproject.csv (2026-08-22; 116,577 mentions, 93,042 BioProjects).

`scripts/explore/plot_reuse.py` writes figures/reuse.png,
reuse_by_study.csv and reuse_classes.csv.
- Later papers = distinct papers mentioning any of a study's BioProjects,
  minus the study's own paper. The own paper is found from the study DOI
  turned into PubMed / Europe PMC IDs (data/audits/reuse/doi_pmid.csv;
  1,006 of 1,036 DOIs found through the Europe PMC REST search). Own
  paper found among the mentions: 807 studies.
- Lower bound: only papers whose text Europe PMC mines (mostly open
  access).
- Studies with no BioProject are left off.

Studies with a BioProject (3,822):

| Later papers | Studies | Samples | Mapped |
|---|---|---|---|
| 0 | 3,329 | 284,522 | 211,661 |
| 1 | 337 | 72,983 | 39,409 |
| 2–4 | 134 | 36,810 | 29,036 |
| 5–9 | 18 | 16,990 | 15,526 |
| 10 or more | 4 | 574 | 156 |

On the map, cruise tracks of reused datasets stand out (Malaspina,
GEOTRACES and GO-SHIP-like lines, Tara). A "most often mentioned" panel
was dropped: its top entries are hub or non-marine records (A2j: an
Achromobacter genome, rheumatoid arthritis gut, Caprinae gut, ice cream).
Rerun after the A2j cleanup.

Within the export, 25,663 samples are linked to more than one exported
study, across 389 studies. These are mostly Tara Pacific multi-assay
records and reanalyses (metaPR2, primer coverage).

### M1. Pipeline figure for the Methods (2026-12-10)

`figures/pipeline.png` from `scripts/explore/plot_pipeline.py` (PNG only,
Arial, no title). The counts are typed into the script, copied from
docs/pipeline_overview.md and this file, export faire_2026-12-04_strict.
- Discovery: 3,624 seed DOIs; crawls of ENA, MGnify, JGI GOLD, Qiita and
  CNCB GSA; citation expansion of 143 studies, then paused.
- Ingest: 10,100 studies.
- Paper access: full text 5,165, paywalled 1,131, no paper 3,804.
- Re-extraction: 3,573 papers (Claude 3,015, Codex 558).
- Curation: 1,840 studies flagged not marine; samples 1,009,474 before
  curation, 439,045 after.
- Output: 7,605 studies, 9,234 study x assay rows, 439,045 samples, 386,851
  runs.

MG-RAST is left out, because none of its studies are in the 12-04 export.

### W1. Website draft (2026-12-04)

`site/index.html` (single page, published as a private Claude artifact for
review: https://claude.ai/artifact/EJgUtELcQZzrrNMuvnAQw9), data from
`scripts/site/build_site_data.py data/snapshots/faire_2026-12-04_strict
site/data` (site/data/ is git-ignored; rebuild after each export).
Sections: headline counts, sample map (2 degree cells), study browser
(search, method / paper / source filters, detail row with links to
doi.org, NCBI and ENA, "Show on map"), FAIRe field completeness (by table
and requirement level), studies by discovery source, how the dataset is
built and what is being added. Ocean palette; type in Merriweather and
Source Sans (the US Web Design System faces NOAA sites use).
Counts on the site come from the fixed 12-04 export: 7,605 studies,
439,045 samples, 386,570 libraries, 3,766 BioProjects, 301,362 samples
with coordinates. Study titles are not in the export: until
`scripts/site/study_titles.py` (cluster, read-only) is run, studies are
labelled by DOI or BioProject.

**Figures redrawn from the fixed 12-04 export (2026-12-04).** figures/:
dataset_overview, fill_ecology, funnel, study_sources (PNG) and
dataset_counts.csv. Totals: 7,605 studies, 9,234 project rows, 439,045
samples (4,935 studies list samples), 386,570 libraries (3,350 studies),
3,766 BioProjects, 2,670 paper-only studies; by access 4,128 full text /
965 paywalled / 2,512 no paper. Funnel unchanged (1,756 -> 160, 9.1%;
full text 1,200 -> 160, 13.3%): the 725 restored studies are paper-only.
Sources: Seed DOI lists 3,067 of 3,154 exported.

**Website v2 (2026-12-04).** Titles from data/audits/study_titles.csv
(7,399 of 7,605 studies; publication_year is empty in the DB, so no year).
Map: 1 degree cells, warm sequential ramp (yellow to dark red) on the pale
sea for contrast; drag a box or click a cell to filter the table to
studies with samples there (samples column switches to "in area"); a
"Clear map selection" button above the map, a summary card below it and a
removable "Map area" chip above the table; the map redraws from the table
filters (method, paper, source, search). Each study record carries its
samples per 1 degree cell. GitHub Pages: scripts/site/build_pages.py
(full HTML document + data in site_dist/) and
scripts/site/publish_pages.sh (force-pushes site_dist/ as the gh-pages
branch). Site counts samples with coordinates in valid ranges (301,362);
dataset_counts.py counts numeric coordinates (302,255).

**Website v3 (2026-12-04).** Map scale white (few samples) to dark blue
(many) on a darker sea; selection box in orange so it stands apart from the
scale. Study detail shows study_factor, the one-sentence LLM summary of the
abstract (extraction/study_factor.py); 2,933 of 7,605 studies have one (45%
of project rows). Downloads (artifact `downloads` capability; a normal
browser download on a plain web host): FAIRe tables for the listed studies
(zip; samples can be limited to the map area, runs then follow the kept
samples), sample + run accessions (csv: study, BioProject, samp_name,
coordinates, date, env_medium, lib_id, seq_run_id, file names), and the full
dataset (zip of the three tables as .csv.gz, built by joining gzip pieces).
Selections over 150,000 samples are pointed to the full dataset. Data: the
strict tables split into 32 pieces by study (+ 32 pieces of rows shared
across pieces), gzip stored as base64 .txt because artifacts do not serve
.gz (61 MB); checked: main pieces = export rows (project 9,234, sample
439,045; runs 386,570 = 386,851 minus the 281 libraries of no exported
study).

**0 libraries but samples (1,595 studies, 45,747 samples):** CNCB GSA 1,207
studies (their runs are GSA CRR accessions, which we do not fetch; only
the BioSample-like records), JGI GOLD 352 (GOLD records and BioSamples
without public SRA runs; single-cell and isolate projects), 36 others.
818 have no paper. The samples are real records; their sequences are
elsewhere (GSA, JGI IMG) or not public.
