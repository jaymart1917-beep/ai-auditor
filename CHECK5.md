# Fixing the year-to-year check (checks-v4)

Written on 2026-12-25, before any code was changed. The project owner approved Phase 3 and chose to fix check 5 before finishing the app.
Work happens on the branch `check5-rework` (first named `checks-v4`, like the tag). checks-v1 to v3 and the held-out results stay as they are.

## Why
On 108 held-out filings, checks-v3 raised 94 flags with check 5 and 88 were wrong. Fixes made on the tuning filings didn't carry over well enough.

## What may be used
- The 72 tuning filings and the 108 held-out filings with no known corrections, with their labels. **The held-out set is practice material from now on,** so no result on it is a fair score.
- A fair score needs new companies that nobody has looked at. That is a separate step and needs the project owner's approval.

## Rules for a fix
1. **It fixes a general cause.** No company name, company tag or single filing's wording in the code.
2. **It must help at least two companies,** unless it corrects a plain programming mistake. The table of fixes shows how many companies each one helps, because a fix that helps one is likely to be overfitted.
3. **A sentence alone never explains a flag.** The amounts must agree too, as in v3.
4. **It may not hide errors.** Measured against v3, on the same filings:
   - planted errors in last year's numbers that check 5 catches: at most 1 percentage point fewer, tuning and held-out together;
   - extra planted errors, because one per filing is too few to notice a loss: up to 12 more lines per filing, drawn with a fixed seed, with the kinds 0.5%, 5%, 20%, swapped digits and
     wrong sign in turn: at most 1 percentage point fewer, too;
   - flags labelled real: every one that v4 no longer raises is listed with the reason, and it counts against v4.
5. **Checks 1 to 4 aren't touched.** Their 12 wrong flags are a separate question.
6. New flags that nobody has judged count as wrong until they are judged.

## What is reported
False alarms by filing with wrong individual flags beside it, planted errors caught, and real flags kept, for v3 and v4, on the tuning set and the old held-out set apart. Then work stops for approval.

## Causes of check 5's wrong flags on the held-out filings, before any fix
| | Cause | Examples of what happened |
|---|---|---|
| A | Two different lines were compared | A tag was used on another line last year, or two lines share a tag |
| B | The filing explains the change, but in words the check doesn't know | "corrected such errors", "updated the presentation", "adjusted to conform" |
| C | A stock dividend changed the number of shares | The check knows stock splits only |
| D | A line was split or folded into another, and the amounts agree | The company's own adding-up rules don't show it |
| E | Shares printed in thousands were read as single shares | Only the scale differs |

## Results, 2026-12-25 (practice scores, not a fair test)
Every filing below was studied while the fixes were made, so expect worse numbers on new companies. When v3 moved from tuning to held-out filings, its false alarms went from 0% to 20.4%.
Full output: `phase3/check5-results.txt`. Run it again with `python -m phase3.check5 run NAME` and `compare`.

| All five checks | v3 | v4 draft |
|---|---|---|
| Old held-out set: false alarms by filing | 22 of 108 (20.4%) | 12 of 108 (11.1%) |
| Old held-out set: wrong individual flags | 100 of 108 (92.6%) | 36 of 44 (81.8%) |
| Tuning set: false alarms by filing | 0 of 72 | 0 of 72 |
| Tuning set: wrong individual flags | 23 of 40 (57.5%) | 2 of 19 (10.5%) |
| Flags labelled real, both sets | 25 | 25 (none lost) |

| Check 5 alone, both sets | v3 | v4 draft |
|---|---|---|
| Wrong flags | 110 | 25 |
| Planted errors caught, one per filing | 143 of 150 (95.3%) | 145 of 150 (96.7%) |
| Extra planted errors caught | 1,669 of 2,045 (81.6%) | 1,685 of 2,045 (82.4%) |
| Extra planted errors wrongly explained | 20 | 14 |

Most missed extra errors are wrong signs in the data (302 of v3's 375). The page still prints the right number there, and the check goes by the page.
Checks 1 to 4 give exactly the same results as in v3 on all 180 filings.

## The fixes
| Fix | Companies it helps |
|---|---|
| When tags moved between lines, match lines by wording and amount | 8 |
| Follow a line that was split off or folded in, to the dollar | 6 |
| A general "reclassified" sentence counts, if the line and its total changed by amounts that agree and neither net income nor equity changed | 3 |
| "Corrected such errors" and "led to the restatement of the Annual Report" count as reasons, if the sums agree | 2 |
| Stock dividends | 2 |
| Closing cash that follows an explained change in cash | 2 |
| Share counts whose data left out the thousands (this already worked for dollars) | 1, a plain mistake |
| Two crashes: one in check 5, and one while reading a filing, which had stopped two corrected filings | 3 |

Two fixes make the check stricter:
- Names of legal papers ("Amended and Restated Employment Agreement") and sentences that say figures were *not* restated no longer count as reasons. v3 accepted both.
- For "the sums agree", the exact number has to be the one that was added up. This catches planted errors in opening and closing cash that v3 explained away.

One fix was built and taken out: following small split lines through every year helped one company and hid one planted error.

## What is still wrong
Check 5's 25 wrong flags are in 7 companies, and each has a cause of its own, so fixing them would break rule 2: Mitesco 9, OPAL Fuels 8, Huntington 2, Vistra 2, Authentic Holdings 2, Riley 1, CareView 1.
- Authentic Holdings and Riley are new: v3 had explained them with sentences that don't explain anything. Authentic's two flags haven't been judged, so they count as wrong.
- 7 of the 12 filings with a false alarm are flagged only by checks 1 to 4, which weren't part of this work.
- Aflac's and XPLR's changes are explained with a sentence that is only loosely related.
- 18 real changes at DigitalOcean that v1 flagged are still explained, as in v2 and v3.

## Frozen as checks-v4, 2026-12-25
The project owner approved freezing this version. The tag is `checks-v4` and its fingerprint is in `phase3/frozen-v4.json`.
- No more changes to these checks. A later fix would be a new version.
- checks-v4 has no fair score yet. That needs companies nobody has looked at: a list the project owner approves and a download they start.
- checks-v3 stays the version of the finished held-out run, so that run is scored from its tag or from `master`, where the checks are still v3.
