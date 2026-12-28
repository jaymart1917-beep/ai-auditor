# AI Auditor plan

**Goal:** the most advanced version this PC can run, measured honestly.

**Core question:** can it catch real errors without raising false alarms on filings with no known corrections?

Work stops after each phase for approval.

| Phase | What it delivers |
|---|---|
| 1 | One company's 10-K: three statements beside their source links |
| 2 | Arelle and DQC rules as a base, plus the five checks, on 10 companies from different industries |
| 2B | Added checks and ranking. Starts only after Phase 2 passes |
| 3 | Accuracy test, comparing four versions |
| 4 | AI explanations with citations |
| 5 | Double-click desktop app |
| 6 | README: methods, results, limitations, what didn't work |

## Who decides what
- **Only code can raise a flag.** It also sets every label: Pass, Explained, Needs review, Couldn't check.
- **The AI can explain a flag or suggest a legitimate reason.** It can't create, dismiss, relabel or re-rank one.
  "Explained" therefore needs a reason that code confirmed. An AI suggestion alone leaves the flag at Needs review.
- **Code checks every quote.** A quoted passage must exist word for word in the filing, or it isn't shown and the
  report says no supporting passage was found. Only differences in spacing and line breaks are ignored.
- A real quote can still be irrelevant, so the report shows it with a link for the reader to judge.

## Phase 2: base rules and the five checks

### Licenses (checked 2026-12-22)
| Component | License | What it means here |
|---|---|---|
| Arelle 2.49.0 | Apache 2.0 | Free to use. Needs Python 3.11+, which this project has |
| Xule (runs the DQC rules) | Apache 2.0 | Free to use |
| DQC rules | XBRL US's own terms | Free to copy and use if the copyright notice stays. The rules themselves may not be modified, so they run exactly as published |

### Approach
- Install a pinned release, and record the Arelle and rule versions with every result.
- Give Arelle the cached filing files so it makes no SEC requests of its own. Taxonomy files come from their publishers.
- The current DQC release has US rules for the 2023 to 2026 taxonomies only. Outside those years the result is Couldn't check.
- By title, DQC rules overlap checks 1, 2 and 4 (for example DQC_0004, 0057, 0118, 0126). Read those rules first,
  then record what each of my checks adds. Drop or narrow any that adds nothing.
- When DQC and my checks find the same inconsistency, show it once and credit both.

- Arelle runs two filings at a time, and stops itself at 5 GB each or when the PC is down to 2 GB free. If an SEC
  reference file is missing, the result is "couldn't run" with the file named.

### How a changed prior-year number gets "Explained" (check 5)
Code decides this. The AI plays no part.
1. Every dollar of the change must show up in other lines, and the total above them must be unchanged. If not, it's Needs review.
2. It also needs one of these:
   - a sentence in the filing that says prior-year amounts were reclassified, revised or moved to held for sale, or
   - proof that a line was split or combined (a line appeared or disappeared for exactly that amount).
3. A shift between lines that both already existed, with no supporting sentence, stays Needs review.

**Two kinds of Explained, always counted separately.** "Explained" means a quote from the filing backs every
explained number in that check. "Explained: Math only, no note found" means the numbers account for the change but no quote was found.
This applies to every check. Phase 2 has 4 with a quote and 2 math only (UNH check 5, Duke check 4).

### What the checks can't see
- A line that no total includes, such as cash paid for interest or taxes. Only check 5 covers it, and only for prior years.
- An error no larger than the rounding in the numbers added up.
- Subsidiaries or operating partnerships that share a filing (Duke Energy, Prologis). Only the parent's numbers are checked.

**First look, not the Phase 3 accuracy test:** changing one current-year number at a time by 5% in these 10 filings, checks 1 to 4
flagged 802 of 858. Of the 56 misses, 42 were about the size of rounding. These are the same filings the checks were
built on, so expect lower numbers in Phase 3.

### What the DQC rules added
Rules v31.0.9 ran in full on all 10 filings. Apple had no findings.
- 38 findings. 35 are about how data was tagged, not about numbers that don't add up.
- 3 compare numbers. Two are Prologis's partnership earnings per unit: the rule used income before Class A's share. With the
  common-unit income the filing reports, both match (3.30 and 4.02). One is Duke Energy: a 4M total made of a single
  4M part, which the rule expects to be larger. None is an inconsistency.
- So DQC isn't automatically right. Its findings get the same "assume it's a mistake first" review, and tagging findings
  should be shown apart from number inconsistencies.
- Overlap: DQC_0004 covers check 1, and DQC_0118/0126 cover check 2 for the current year only. On changed copies of CVR's data they
  caught all three planted errors. My checks add prior years to check 2, plus checks 3, 4 and 5. Phase 3 will measure the difference.

### What "passes" means
All five checks run on all 10 companies, every flag has been checked by hand against the filing, and no flag turned out
to be a mistake in this tool.

## Phase 2B: added checks (not before Phase 2 passes)
1. Multi-year trends. An unusual change isn't an inconsistency, so these are shown as "worth a look," never as errors.
2. Quarterly vs. annual totals. Companies rarely report Q4 separately, so compare only what the filings state.
3. Notes vs. statements.
4. Text vs. tables.

**Ranking:** flags are sorted by size (relative to total assets, revenue or net income) and confidence. Confidence comes
from code, such as tagging quality and that check's measured accuracy on the tuning set, never from the AI's own opinion.

## Phase 3: accuracy test
The detailed test plan, with sample sizes, is in PHASE3.md. Where the two differ, PHASE3.md is right.

### Filings with no known corrections
- Always say "no known corrections," never "clean." An absence of corrections doesn't prove a filing is right.
- Only count a filing if it is old enough that a correction would likely have appeared by now.
- Set the minimum age from data: measure the time from original filing to correction in the real corrected
  filings collected below, and choose the cutoff before running the checks. Report the cutoff and the share of
  corrections that took longer than it.
- Exclude a filing if a later 10-K/A, 8-K Item 4.02 or 10-K corrected its numbers.
- The false alarm rate is measured on this group and reported as an estimate.

### Planted errors
- Plant errors only in copies of filings with no known corrections. Never alter the cached originals.
- Record the type, size and location of each error, and report the catch rate by type and size.

### Real corrected filings
1. Use 8-K Item 4.02 only to find companies with errors. It is not a source of corrected numbers.
2. Get the corrected numbers from the later 10-K/A or 10-K.
3. Compare them with the original filing, line by line, to establish what actually changed.
4. Drop 10-K/As that changed no financial statement numbers (for example, those adding only Part III).

Each real correction goes into exactly one group, decided from the original and corrected numbers
before looking at what the tool flagged:

| Group | Meaning | Counted in the catch rate? |
|---|---|---|
| Within what this tool checks | The error broke a relationship one of the five checks tests | Yes: caught or missed |
| Outside what this tool checks | The original numbers were wrong but still agreed with each other, such as a judgment error in revenue timing | No. Reported separately, with a count and share of all real corrections |
| Couldn't check | The data needed is missing | No. Reported separately |

- If the tool flags an "outside" filing for an unrelated reason, that is not a catch.
- Check 5 compares a filing with the year before, so a later filing that shows restated prior-year numbers may be
  flagged there. That detects a correction already made public, not the original error. Report it on its own line,
  never as a catch.

### Splitting and reporting
- Split into tuning and held-out sets before tuning, by company, so no company is in both.
- Planted-error copies stay in the same set as the filing they came from.
- Run the held-out set once, after tuning is finished.
- Report planted and real results separately, with counts beside every percentage. Never blend them into one score.

### Four versions on the same held-out data
| Version | What can raise a flag |
|---|---|
| DQC rules only | DQC |
| My checks only | My checks |
| AI only | The AI. This is a measurement baseline and never ships |
| Everything combined | DQC and my checks. The AI only explains |

- Because the AI can't raise or dismiss flags, the combined version's catch and false alarm rates will equal DQC plus
  my checks. The AI's contribution is measured separately: how often its quotes are real, and how often its suggested
  reason is right.
- The AI-only version gets the same statements as the others. qwen3-8b can't read a whole 10-K at once on an 8 GB card.
- DQC's 2023 to 2026 coverage and the minimum filing age pull in opposite directions. Report results on the filings every
  version can run, and give each version's Couldn't check count.

### FinVerBench (arXiv 2605.29586)
An outside benchmark of 10-K data for 43 S&P 500 companies with planted errors. It is a preprint, not peer reviewed.
The test data is public at `github.com/SiluPanda/finverification-bench`.

- **No license.** Keep any copy in the gitignored `data/` folder, don't redistribute it, and cite the paper.
- **Two versions only.** Its test items are simplified text without XBRL files, so DQC can't run on it. It can compare my
  checks (adapted) with AI only. The four-way comparison uses our own held-out set.
- **Its "clean" labels need screening.** The Alphabet item labelled as having no error shows prior-year liabilities of
  119,013 plus equity of 251,635 against total assets of 402,392, a gap of 31,744. A checker that flags this is right but
  would be scored as a false alarm. Screen every item with code first, and report results both as labelled and screened.
- **Use the rounded items as the main result.** The paper says unrounded planted errors leave telltale decimals.
- Leave out items where the planted error isn't visible or changed nothing.
- Keep its companies out of our tuning set.
- Lesson for our own test: in the paper, 9 of 14 AI runs flagged 95 to 100% of statements that had no planted error.

## Standing rules
- Python does all the math. Missing data is never guessed.
- Every number links to its source filing.
- Say "inconsistency," never "fraud." Not an audit opinion or investment advice.
- Never run the model while another program has one loaded. (AI Forecaster, which this used to wait for, was deleted on December 27, 2026.
  The finished tests in `phase3` still check for it and won't start a new run. They stay unchanged to keep their fingerprints valid.)
