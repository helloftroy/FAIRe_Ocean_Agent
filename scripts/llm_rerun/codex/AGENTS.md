# Methods extraction from eDNA / microbial ecology papers

You read one paper at a time and write what its Methods report, as JSON,
for the FAIRe (FAIR eDNA) metadata standard. Each value you write must be
backed by a verbatim quote from the paper file. Missing is fine; guessing
is not.

## Files

- `manifest.csv`: one row per paper, in work order (priority 1 first).
- `papers/<paper_id>.md`: header, "Regex hints", abstract, Methods text.
  The hints come from a regex search and may be wrong or incomplete;
  check them against the text, never copy them without a quote.
  Every hint primer sequence must end up either in `assays` (quoted
  from the Methods sentence that prints it, often with spaces:
  "5 '-CCT AYG GGR BGC ASC AG-3 '") or in `notes` with the reason it
  is left out (isolate, qPCR, adapter, blocking oligo ...).
- `results/<paper_id>.json`: your output, one file per paper.
- `validate_result.py`: checks one result (or `--all`).
- `example_result.json`: a finished, valid result for paper
  `10_1007_s00227_023_04235_y` (two extraction kits, two quotes).

Do not edit `papers/`, `manifest.csv` or `validate_result.py`. No internet
lookups; use only the paper file.

## Messages with the reviewer

A second agent (Claude) reviews your results between sessions.

- `review_notes.md` (if present): corrections and decisions from the
  reviewer. Read it at the start of every session; it overrides this file
  where they differ. Do not edit it.
- `codex_log.md`: yours. At the end of every session append a short entry:
  date, paper_ids finished, papers you could not finish and why, and any
  question about the rules (quote the paper and the rule). Do not rewrite
  earlier entries.

## Work loop

0. Read `review_notes.md` if it exists.
1. Take the next papers in `manifest.csv` order that have no
   `results/<paper_id>.json` yet. Do the number of papers you were asked
   for (default 20), then stop.
2. Read the whole paper file.
3. Write `results/<paper_id>.json` (format below).
4. Run `python3 validate_result.py results/<paper_id>.json` and fix every
   error it reports. A result counts as done only when it validates.
5. At the end, run `python3 validate_result.py --all`, append your entry to
   `codex_log.md`, and report how many papers you finished and any you
   could not.

## Output format

```json
{
  "paper_id": "10_1007_s00227_023_04235_y",
  "study_kind": {"value": "amplicon", "quote": "..."},
  "assays": [
    {
      "target_gene": {"value": "16S rRNA", "quote": "..."},
      "target_subfragment": {"value": "V3-V4", "quote": "..."},
      "pcr_primer_name_forward": {"value": "341F", "quote": "..."},
      "pcr_primer_name_reverse": {"value": "805R", "quote": "..."},
      "pcr_primer_forward": {"value": "CCTAYGGGRBGCASCAG", "quote": "..."},
      "pcr_primer_reverse": {"value": "GACTACHVGGGTATCTAATCC", "quote": "..."},
      "pcr_primer_reference_forward": {"value": "Klindworth et al. 2013", "quote": "..."},
      "pcr_primer_reference_reverse": {"value": "Klindworth et al. 2013", "quote": "..."},
      "ampliconSize": null,
      "annealingTemp": {"value": "55", "quote": "..."},
      "pcr_cycles": {"value": "30", "quote": "..."}
    }
  ],
  "fields": {
    "neg_cont_0_1": {"value": "1", "quote": "..."},
    "pos_cont_0_1": null,
    "nucl_acid_ext_kit": {"value": "DNeasy PowerSoil Kit (Qiagen)", "quote": "..."},
    "...": null
  },
  "notes": ""
}
```

Every value is either `null` (the paper does not say) or
`{"value": "...", "quote": "..."}`. Every key listed below must be present.

**quote**: copied character for character from the paper file (spaces
and line breaks may differ), at most 400 characters, and it must contain
the information. When a value combines several places (two kits for two
sample types), give a list of quotes and join the values with " | ". Do not repair or join words inside the quote; put the
cleaned form in `value`. Never shorten a quote with "..."; give a list
of quotes instead. PDF text may contain manuscript line numbers or
"###" headings in the middle of a sentence: copy them as they are, or
quote a shorter piece without them. Use only the keys listed here. In values use a plain hyphen "-" and remove
spaces PDF text inserted into names ("27 F" -> "27F").

Write each field by its key and check that the quote supports that key:
the validator flags values that look shifted by one key (a platform in
`nucl_acid_ext_lysis`, a kit in `instrument`, a clustering method in
`seq_kit`).

### study_kind (one of)

- `amplicon`: PCR-amplified marker genes sequenced as a community
  (metabarcoding, 16S/18S/ITS/COI/12S amplicon sequencing, also 454 and
  clone libraries of environmental DNA).
- `shotgun_metagenome`, `metatranscriptome`
- `isolate_or_culture`: single organisms, strains, species descriptions
  ("sp. nov.", "type strain"), cultures, genomes of isolates.
- `qpcr_ddpcr`: targeted detection or quantification (qPCR, ddPCR).
- `other`, `unclear`

### assays (list; empty for isolate_or_culture and qpcr_ddpcr)

One entry per amplified marker that was sequenced for the study's
community data, whatever the main study_kind: a shotgun metagenome paper
that also sequenced 16S amplicons lists that amplicon assay. Amplicon data
from earlier papers that is only re-analysed goes in `notes`, not here. Leave out primers used only for something else (host
barcoding, Sanger sequencing of clones or isolates, qPCR standards,
sequencing primers): mention them in `notes`.

- `target_gene`: e.g. "16S rRNA", "18S rRNA", "ITS", "COI", "12S rRNA",
  "rbcL", "nifH". Gene only, no region.
- `target_subfragment`: hypervariable region or named fragment, e.g.
  "V4", "V3-V4", "V9", "ITS2". Never a primer name.
- `pcr_primer_name_forward` / `_reverse`: as written ("515F", "Uni519F",
  "mlCOIintF"). Direction as the paper gives it. If the paper names only
  the primer set ("LSU1"), give that name for both, without adding
  "forward"/"reverse".
- `pcr_primer_forward` / `_reverse`: 5'->3' sequence, upper-case IUPAC
  letters only (ACGTRYSWKMBDHVNI), no spaces, no adapters, barcodes or
  linkers. Only when the paper prints the sequence; never from memory.
- `pcr_primer_reference_forward` / `_reverse`: the citation the paper
  gives for the primer, as written in the text ("Parada et al. 2016").
- `ampliconSize` (bp, number only), `annealingTemp` (degrees C, number
  only), `pcr_cycles` (number only) of the PCR that used this entry's
  primers (not a first-round PCR with other primers, not the index PCR).
  Touchdown or two-phase programmes: a range for the temperature
  ("46-62") and the total number of cycles.

### fields

- `neg_cont_0_1`: "1" if negative controls (extraction blanks, field
  blanks, PCR no-template controls) were used for the sequencing work;
  "0" only if the paper says none were used. Not mentioned: null. Blanks
  in unrelated assays (growth media, chemistry) do not count.
- `neg_cont_type`: what kind, as written ("extraction blank; PCR
  no-template control").
- `pos_cont_0_1`: same rule, for positive controls / mock communities.
- `samp_collect_device`: e.g. "Niskin bottle", "box corer", "sterile
  syringe".
- `size_frac`: filter pore size used to capture DNA, e.g. "0.22 um";
  several as "0.22 um | 3 um".
- `filter_material`: e.g. "polyethersulfone", "polycarbonate".
- `samp_vol_we_dna_ext`: volume or mass that DNA was extracted from, with
  unit ("1 L", "0.25 g").
- `samp_store_temp`, `samp_store_sol`, `samp_store_dur`: storage
  temperature ("-80 C"), solution ("RNAlater"), duration ("until
  extraction", "6 months"). `samp_store_sol` is a preservative the sample
  sits in (RNAlater, ethanol, DESS, Longmire, lysis buffer); flash-freezing
  in liquid nitrogen or on dry ice is not a solution (null).
- `nucl_acid_ext_kit`: the DNA/RNA extraction kit, name and maker; not
  clean-up, concentration or PCR-purification kits. `nucl_acid_ext_lysis`:
  lysis method if stated (bead beating, enzymatic ...).
- `platform`: the technology only, e.g. "Illumina", "Ion Torrent",
  "PacBio", "Oxford Nanopore", "454"; never the model. `instrument`: model, e.g. "Illumina MiSeq". When the
  paper used different instruments for different data (HiSeq for
  metagenomes, MiSeq for amplicons), give both joined with " | ".
  `seq_kit`: e.g. "MiSeq Reagent Kit v3 (600 cycles)".
- `otu_seq_comp_appr`: how reads were clustered or denoised into OTUs /
  ASVs, with tool ("DADA2 ASVs", "97% OTUs with UPARSE"). Not for DGGE,
  RFLP, clone libraries, BLAST / read classifiers or assembly: null
  (mention in `notes`).
- `otu_db`: reference database for taxonomy, with version ("SILVA 138").

### notes

Short free text: anything that did not fit (other primer sets, two
studies in one paper, text that looks truncated or garbled).

## Rules

- Only what this paper says about its own work. A cited method counts
  only if the paper says it was used ("following Smith et al. 2015, DNA
  was extracted with ...").
- If the Methods text looks cut off or missing (for example only Results
  are present), set what you can and say so in `notes`.
- Text from PDFs can be damaged: "5 0-" or "5'" for 5', split words,
  spaced sequences ("CCT AYG GGR"). Quote it as it appears; clean the
  value.
