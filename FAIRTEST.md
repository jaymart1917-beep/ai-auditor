# Fair test of checks-v4

Written on 2026-12-25, before any new company was drawn. The rules above the log were committed before the first rehearsal of the draw.
These rules follow PHASE3.md. Where this page says nothing, PHASE3.md applies.

## The question
On filings nobody has looked at, does checks-v4 raise fewer false alarms than checks-v3 and still catch as many errors?

## What is tested
- **checks-v4 is the main version, with checks-v3 beside it.** Both are frozen. Their files are run from their tags.
- DQC and the AI aren't run again. Neither one changed, and the AI button stays off.
- No real corrected filings this time. v4 changed only check 5, and a check 5 flag doesn't count as catching a correction.

## How the companies are chosen
Code picks them (`phase3/fair_list.py`). Nobody adds, drops or swaps a company by hand.
1. **Order:** the same random order as in Phase 3 (`phase3/draw_order.csv`). It was fixed on 2026-12-23, before checks-v2, v3 and v4 existed.
2. **Skipped:** the 180 companies and 60 corrected companies of Phase 3, and everyone in `phase3/excluded.csv`.
3. **Eligible, and no known corrections:** exactly rules 4 and 5 of PHASE3.md section 1, with the same 2024 filings, so the results can be compared with v3's held-out score.
4. **Also skipped: a company tied to one already used or already picked.** Tied means a filing in common (ownership reports don't count), the same tax number, the same current or former
   name, or both the same phone and the same address. Otherwise a parent and its subsidiary could count twice, or could already have been studied.
5. **Groups:** 12 industries x 3 sizes, 5 companies each, so up to **180 companies**. Short groups are filled by rule 7 of PHASE3.md. All of them are test companies. None is for tuning.
6. A company whose filing can't be downloaded or read isn't replaced. It stays in the total and is shown on its own line.

**Why 180 and not 108:** more companies give a narrower error range. If 15% of filings had a false alarm, the 95% range would be about 5 points each way with 180, and 7 with 108.

## Planted errors
- In this year's numbers: 1 line per statement, 7 kinds of error each, as in Phase 3's held-out run.
- In last year's numbers: 1 per filing as in Phase 3, plus up to 12 extra per filing as in CHECK5.md.
- They are drawn by code and saved before any check runs.

## Judging the flags
The same rules and brief as Phase 3 (`phase3/judge-brief.md`):
1. The flags of v3 and v4 are merged. The judge isn't told which version raised a flag.
2. Each filing is searched for a disclosed reason before a flag can be called real.
3. Every flag is judged twice, the second time without seeing the first label. If the two disagree, it is can't tell. How often they disagree is reported.
4. Can't tell and unjudged flags count as false alarms.
5. **The project owner judges 10 random flags before seeing any score.** Code draws them, using the fingerprint of the saved results, from v4's flags, and from v3's only if v4 has fewer than 10.
   - They come with both numbers and links to the filings, but without the judges' labels.
   - No score is counted or shown until the owner's 10 labels are saved, or the owner says in writing to go on without them. If so, the report says it.
   - **If there are fewer than 10 flags in all, the owner judges every one.**
   - **Both labels are saved for each flag:** the owner's and the judges'. The number the owner disagreed with stands next to the score, everywhere the false alarm numbers appear.
   - **If the owner disagrees on 2 or more, the false alarm numbers are called unreliable.** They stay marked that way until every flag, not only those 10, has been judged again with a written reason and a quote
     from the filing. The first labels are kept, and both sets of numbers are published.
   - The owner's label is the final one for that flag.
   - Any difference between the two labels is a disagreement, also between our mistake and can't tell. The judges' label is the one after both rounds.

## What is reported
- **Main result:** false alarms by filing with wrong individual flags right beside it, for v4 and v3, each with a 95% range by company.
- **Three tables, always together: checks 1 to 4, check 5, and all five checks.** Each one shows v4 and v3, with false alarms by filing, wrong individual flags right beside it, real flags,
  and planted errors caught, with 95% ranges. v4 changed only check 5, so an average alone could hide where a result comes from.
  - Each table counts only its own checks' flags. A filing can have a false alarm in both parts, so the two parts don't have to add up to the table for all five.
  - Errors planted in this year's numbers and errors planted in last year's numbers are shown on separate lines. Only check 5 compares last year's numbers.
  - "Better" is decided on all five checks together, as written below. The other two tables can't replace a bad result there.
- The difference between v4 and v3 on the same companies, with its own range.
- Planted errors caught, all lines and covered lines; real flags found by each version; filings that couldn't be read.

**What will count as better, decided now:** v4's false alarms by filing are lower, the 95% range of the difference doesn't include zero, and v4 catches at most 1 percentage point fewer planted
errors than v3. That last one has to hold for the errors planted in this year's numbers and, separately, for those in last year's. If any of these fails, the report says that v4 wasn't shown to be better.

## Rules for the run
1. Order of work: the project owner approves this plan and starts the list. They approve the list. The test program is then built, rehearsed on the old filings and committed.
   Only after that do they start the filings download and approve the run.
2. One run. No check, rule or score is changed once a new filing has been opened.
3. If it crashes, it resumes from what was saved, and the log says what happened.
4. Whatever the result is, it is published. Afterwards these companies count as used.

## This is the last test
Decided by the project owner on 2026-12-25, before any new filing was downloaded and before the list was approved.
1. **This is the last test, whatever it scores.** There won't be a third set of companies, a second run, or a new test because the score is bad.
2. **checks-v4 is final for this test.** It was frozen on 2026-12-25 at 9:36 AM (tag `checks-v4`, commit bf4abc8, fingerprint in `phase3/frozen-v4.json`), before the program that picks the new list was first run.
   The run stops if those files change.
3. **The result is published as it comes out,** good or bad, with the rule for "better" that is written above.
4. If the checks are ever changed after this test, its score doesn't belong to the changed checks. They would have to be labelled as untested.

## Both tests go in the README
1. The README reports the first held-out test (checks-v3, 108 filings) and this one (checks-v4, up to 180 filings). The first one comes first, in a table of the same size and with the same rows.
   Both are also split into checks 1 to 4, check 5, and all five.
2. For both: false alarms by filing with wrong individual flags right beside it, planted errors caught, the 95% ranges, and the number of filings.
3. The first test's bad results are stated in words, not only in a table: 22 of 108 filings (20.4%) had a false alarm, and 100 of 108 individual flags (92.6%) were wrong.
4. The README says why there is a second test: the first one went badly, the year-to-year check was reworked using those same filings, so they couldn't test it fairly any more.
5. Scores on filings that were studied while making fixes are called practice scores, and are never used as the headline.
6. The README says how to score the first test again: check out the tag `first-heldout-scoring` (commit a697504) and run `python -m phase3.heldout_score`. It needs the saved filings and results in `data/`,
   which aren't in git.

## Known weak points
- The same as in PHASE3.md section 8: only companies listed today, only 2024 filings, and "no known corrections" doesn't prove a filing is right.
- **No small insurers.** All 5 places in that group went to large companies, so the result says nothing about small insurers. Only 1 of the 5 mid-size utilities is really mid-size.
- **Two funds are included:** Grayscale Litecoin Trust and Teucrium Commodity Trust. They aren't ordinary companies.
- **EchoStar has the same controlling owner as CONX,** a company used while making the checks. The results are shown with it and without it.
- Claude wrote the checks and also judges the flags. That is why every flag is published with its quotes and why the project owner gets 10 to check.

## Log
**2026-12-25, the list picker was built and rehearsed offline.** The rules above weren't changed afterwards.
- With the files already here, the rules fill all 36 groups: 180 companies (65 large, 58 mid-size, 57 small by their own size), from 3,541 eligible ones that were never used.
- The rehearsal can't check later corrections for the 180 companies it picked, because their number summaries aren't here yet. The real list will differ.
- Two companies were skipped for a tie: Zoetis (Pfizer) and Madison Square Garden Entertainment (Townsquare Media).
- `download-fair-list.cmd` gets the summaries and picks the real list. It downloads no 10-K. A list that has been picked is never replaced.

**2026-12-25, the project owner approved this plan.** The list wasn't there yet when it was looked for: no log, no list and no new saved file. The double-click file had different line endings from
the older ones, so they were made the same. An offline copy of it runs correctly. No rule changed.

**2026-12-25, added at the project owner's request, before they approved the list:** "This is the last test" and "Both tests go in the README". No other rule changed.

**2026-12-25, the first real run of the list picker crashed. No list was picked and no 10-K was downloaded.**
- **Cause:** Intellinetics reported a net loss of -21.345 for the year 2000, in a 10-K filed in 2012. The program works out how each filing rounds by trying millions, 0.1 million, thousands and
  whole dollars. None fits a number with decimals, and it had no answer for that. Of the 386 number summaries saved so far, this is the only one with such a key number.
- **Fix, for every company:** a whole dollar is the finest step, so such a filing counts as rounded to 1 (`rounding()` in `phase3/choose.py`). Intellinetics is treated like any other company:
  the rules decide whether it is picked.
- **The original selection still gives `phase3-list-2` exactly.** It was rerun offline with the fixed code, and `companies.csv`, `corrected.csv` and `selection.json` are the same.
- **checks-v4 is unchanged:** its files equal the tag and match their fingerprint.
- **Side effect:** `phase3/choose.py` is one of the files fingerprinted for the first held-out run, so its judging and scoring programs now refuse to run on this branch. Its saved results didn't
  change. To score it again, use commit a697504.
- Every error is now saved in `data/phase3/fair-list-log.txt`, and a new run adds to that file instead of replacing it.

**2026-12-25, added at the project owner's request, before any new filing was downloaded:** the three tables under "What is reported". The rule for "better" didn't change.

**2026-12-25, the list is picked: `phase3/fair-companies.csv`, 180 companies. It isn't approved yet, and no 10-K has been downloaded.** Checked afterwards:
- **All 36 groups have 5 companies.** Two were short and filled from other sizes: Utilities, mid-size (4 of 5) and Insurance, small (5 of 5, so it has no small insurer). By their own size: 67 large, 56 mid-size, 57 small.
- **No company from an earlier list:** none of the 180 companies or 60 corrected ones in `phase3-list-2`, the first 10, or the 43 FinVerBench companies. Compared by SEC number, ticker, name and filing.
  Altex Industries was in `phase3-list-1`, and left it before any filing was downloaded. None of the 8,928 saved filing files belongs to any of the 180.
- **Two offline reruns give the same list,** in the same order, with the same summary.
- **Related companies** (180 x 288 earlier ones = 51,840 pairs, with `phase3/related.py`, and a search of the 240 earlier 10-Ks for the new names): no parent and subsidiary were found. Three were skipped while picking:
  Zoetis (Pfizer), Madison Square Garden Entertainment (Townsquare Media) and Bloomia (Air T).
  - **One pair has the same controlling owner:** EchoStar (new) and CONX (tuning, corrected set). CONX's 10-K says Charles Ergen controls both, and that it gets most of its real estate income from EchoStar's affiliates.
    Rule 4 doesn't count shared owners, so EchoStar stays. The result will also be shown without it.
  - Many others share a director or an investment firm, such as Yorktown (Ramaco and Riley Exploration Permian). These reports can be many years old.
  - Limit: a tie that appears in neither the SEC list nor an earlier 10-K isn't seen.
- **Not ordinary companies:** Grayscale Litecoin Trust and Teucrium Commodity Trust are funds. The rules allow them, so they stay.

**2026-12-25, at the project owner's request:** the tag `first-heldout-scoring` marks commit a697504. The first test was scored again from it, and every result file came out the same.
The 10-flag check was already in the rules as one line. It is now spelled out.

**2026-12-25, the project owner approved the list of 180 companies: no swaps and no removals.** Before the test program was built and before any filing was downloaded, the owner added the rules on
their own 10 flags (both labels saved, the disagreements next to the score, 2 or more makes the numbers unreliable, and all flags if there are fewer than 10) and asked for the limits to be stated.

**2026-12-25, the test program is built and rehearsed. No new filing has been downloaded.** Details settled while building it, all before any download:
- What counts as a disagreement, and that the last condition for "better" is checked separately for this year's and last year's numbers. Both are the stricter reading.
- A planted error that crashes the checks counts as missed, and the report says how many did. If a version can't read a filing, its planted errors count as Couldn't check and stay in the total.
- The planted errors are drawn with v4's reading of the filing, and both versions get the same ones.
- When every flag is judged again, code confirms that each quote stands word for word in the filing.
- **Rehearsal on the 108 filings of the first test:** v3's flags and its 2,087 planted errors came out exactly as in the locked results. The report gives the known numbers: 22 of 108 filings and 100 of 108 flags
  for v3, and 12 of 108 and 36 of 44 for v4 (practice). It was also rehearsed with one and with two disagreements, with judging again, and with the owner going on without judging.
- **Mistake found and fixed in the rehearsal:** a save that failed left half a label file, which could then never be replaced. Files are now saved whole or not at all.
- The steps: `download-fair-filings.cmd`, then `phase3.fair approve` and `run`, then `phase3.fair_judge` (sheet, two rounds, combine, ten, owner), then `phase3.fair_score`. Each one refuses to start before the
  one it needs is finished and committed, and the run stops if any program, list or frozen version changes after the go-ahead.

**2026-12-26, the filings are downloaded, and no check has been run on them.** 358 of 360 came through without a problem. No company is replaced.
- **Vestis, the 10-K for the year before:** it has no machine-readable data. Check 5 will be Couldn't check for Vestis. Checks 1 to 4 aren't affected.
- **Lemonade, this year's 10-K:** a temporary SEC server error on one page. The download can be run again for it.

**2026-12-26, at the project owner's request, before the run:** two more limits (the two funds, and EchoStar), and all three tables are also shown without EchoStar.

**2026-12-26, the download was run again and Lemonade's 10-K is complete.** 359 of 360 filings are here. Only Vestis's 10-K for the year before is missing, so check 5 is Couldn't check for Vestis.

**2026-12-26, the project owner approved the single run,** with everything exactly as frozen. If it crashes, it is resumed and logged. The owner gets their 10 flags after the judging, and no judges' label, score or
total before their own labels are saved.

**2026-12-26, the single run and both rounds of judging are finished.** The project owner couldn't judge their 10 flags, so that check is recorded as not done. No labels were filled in, and no agreement is counted.
**No person checked the judges' labels, so the flag numbers are AI-judged only.** That was saved before any score was counted.

**2026-12-26, the results** are in `phase3/fair-results.md` and `.txt`, both labelled as AI-judged only. By the rule set beforehand, checks-v4 was not shown to be better than checks-v3. This was the last test. The notice
in those two files was added by hand below the headings after scoring, and no number was changed. Running the scoring program again writes them without it.
