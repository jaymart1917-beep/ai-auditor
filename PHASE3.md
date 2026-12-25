# Phase 3 test plan

> **This sample does not represent the average public company.** It takes equal numbers from each industry and size, so
> large companies and small industries count for far more than their real share. Every result describes these filings
> only. This sentence goes beside every headline number.

Written 2026-12-23, before any Phase 3 filing was downloaded. The checks are frozen at git tag `checks-v1` (3d55e74).
Changes to this plan after today are listed at the bottom with a reason.

## 1. How companies are chosen
1. **Start list:** the SEC's list of companies with tickers, as cached on 2026-12-23. One row per company.
2. **Removed first:** the 10 Phase 2 companies (and Exxon's old registrant) and the 43 FinVerBench companies.
3. **Order:** sorted by a hash of the frozen commit id and the company's SEC number. Nobody picks it. The result is
   `phase3/draw_order.csv` (7,925 companies). Everyone in `phase3/excluded.csv` is skipped when reached.
4. **Eligible:** files 10-Ks as an operating company, filed one between 2024-01-01 and 2024-12-23 with inline XBRL, and
   filed one the year before. Blank-check companies (SIC 6770) and asset-backed issuers (6189) are out, and so is any
   company with no industry code or size on file. If a company filed two 10-Ks in that window, the first one is used.
5. **No known corrections:** out if there is any 8-K Item 4.02 after that 10-K. The SEC's list doesn't say which year a
   notice covers, so any later one counts. Also out if net income, total assets, equity or operating cash flow for that
   year was later reported differently in any filing, beyond rounding. If net income or total assets can't be compared, the
   company is out too. This uses the SEC's number summaries (`companyfacts`), one file per company, not the filings.
6. **Groups:** 12 industries x 3 sizes = 36 groups. Go down the order and take the first 5 eligible companies in each.
7. **If a group has fewer than 5**, code fills it. Nobody picks a replacement by hand:
   - First, every group takes its own companies. Then short groups are topped up, in the order of the table below, with the
     next unused companies in the draw from the **same industry** and the nearest size, smaller first.
   - A company keeps its real size in all results, whichever group it filled.
   - If the whole industry runs out, the group stays short. The sample is smaller, and the shortfall is reported.
   - A company that fails later (for example, its filing can't be read) isn't replaced. It counts as Couldn't check.
8. **Split:** in each group the first 2 go to tuning and the next 3 to held-out. In a short group, held-out keeps its 3 places
   and tuning gets fewer. The final list is committed before any filing is opened.

**Sizes** are the SEC's filer categories: large accelerated, accelerated, non-accelerated. They are today's sizes, not 2024's,
because the SEC's list only gives the current one.

**Industries**, by the SEC's SIC code. The first match wins:

| Group | SIC codes |
|---|---|
| Health | 2830-2836, 3840-3851, 8000-8099 |
| Technology | 3570-3579, 3660-3679, 7370-7379 |
| Energy and mining | 1000-1499, 2900-2999 |
| Construction and real estate | 1500-1799, 6500-6599, 6798 |
| Food and consumer goods | 2000-2399, 2500-2599, 3100-3199, 3900-3999 |
| Industrial | all other 2400-3999 |
| Transport and communications | 4000-4899 |
| Utilities | 4900-4999 |
| Retail and wholesale | 5000-5999 |
| Insurance | 6300-6499 |
| Banks and other finance | all other 6000-6999 |
| Other services and farming | everything else |

**Why 2024 filings:** they are at least 24 months old, so most corrections should have appeared, and DQC has rules for them. The
share of real corrections that took longer than 24 months will be measured and reported.

## 2. Sample sizes

| | Tuning | Held-out |
|---|---|---|
| Companies with no known corrections | 72 | 108 |
| Planted errors, current year | 504 (1 line each) | 2,268 (3 lines each) |
| Planted errors, prior year (check 5) | 72 | 108 |
| Real corrected filings (at most) | 20 | 40 |

### Error margins are calculated by company
Errors planted in the same filing aren't independent: a filing that hides one error tends to hide others. So:
- Every 95% range comes from resampling whole companies, with all their planted errors, 10,000 times within their groups. The random
  seed is the frozen commit id.
- If everything or nothing is caught, resampling can't give a range. Then the exact range for that many **companies** is used.
- Comparisons between versions resample the same companies for both, so the difference gets its own range.

What to expect. The left range treats every error as independent. The right one is the worst case, where all
errors in a filing behave alike, so only the 108 companies count. The real range will fall between them:

| If we see | If independent | Worst case, by company |
|---|---|---|
| 80% of 324 errors of one kind caught | 75% to 84% | 72% to 87% |
| 50% of 324 | 45% to 55% | 41% to 59% |
| 0 of 108 filings falsely flagged | one result per company | 0% to 3.4% |
| 5 of 108 | one result per company | 2% to 10% |

## 3. Planted errors
- One change at a time, in a copy. The cached filing is never touched.
- Lines are drawn at random, one per statement, from every dollar line. **That includes lines no check covers.**
- Each line gets all 7 changes, so sizes and types are compared on the same lines:

| Kind | Change |
|---|---|
| 0.5%, 1%, 5%, 20% | Raised or lowered by that much (random direction), rounded as the statement is |
| Swapped digits | Two neighbouring digits that differ trade places. The resulting size is recorded |
| Wrong sign | Positive becomes negative, or the reverse |
| Wrong year | Last year's number is placed in this year's column |

- If rounding leaves the number unchanged, nothing was planted. Those are counted separately.
- Separately, one prior-year number per filing is changed by 5%. Only check 5 compares those with last year's filing.

### What counts as caught
Fixed before any Phase 3 data was downloaded. Every planted error gets exactly one result:

| Result | Meaning |
|---|---|
| **Caught** | A check that covers the changed line says **Needs review**, on a comparison that uses that line and wasn't Needs review in the unchanged filing |
| **Couldn't check** | Not caught, and every comparison that uses the line came out Couldn't check |
| **Missed** | Everything else. **This includes an error that was wrongly "Explained"**, with a quote or by math only. Those are also counted on their own line |

- A Needs review somewhere else doesn't count as caught. It is reported separately as "flagged in the wrong place."
- Couldn't check is always shown as its own number. It is never removed from the total, so it lowers the catch rate.

### Two catch rates
1. **All lines:** caught, out of every planted error.
2. **Lines the checks are meant to cover:** caught, out of the errors planted in those lines.

"Meant to cover" is decided from the unchanged filing, before errors are planted, and never from whether a check worked:

| Check | Lines it is meant to cover |
|---|---|
| 1 | Total assets, liabilities, temporary equity, noncontrolling interests, total equity, and total liabilities and equity |
| 2 | Every total or part named in the company's own adding-up rules for that statement, even if the comparison can't be done |
| 3 | Net income, wherever it is printed on the income and cash flow statements |
| 4 | Opening and closing cash, the change in cash, and cash and restricted cash on the balance sheet |
| 5 | Every prior-year number that last year's filing also shows |

A line that none of these covers, such as cash paid for interest, can only be missed. It counts in the first rate and not the second.

## 4. Real corrected filings
- 8-K Item 4.02 only finds the companies. Corrected numbers come from the later 10-K/A or 10-K.
- The original is the newest 10-K filed before the notice, on or after 2023-07-01 (so DQC has rules for it), where net income,
  total assets, equity or operating cash flow for that year was reported differently in a later 10-K/A or 10-K.
- Any SEC filer can qualify, including ones no longer listed. They are put in the same kind of hash order, and the first 60 that qualify
  are used. Every third one goes to tuning, the rest to held-out. These are chosen first, and none is also in the other groups.
- If fewer than 60 qualify, the sample is smaller and the number is reported.
- Each correction is put in one group from the original and corrected numbers, before seeing any flags: **within what the checks test**,
  **outside what the checks test**, or **couldn't check**. Only the first counts toward a catch rate.
- Expect most to be "outside": a wrong number that is carried through every statement still adds up.

## 5. The four versions

| Version | Unchanged held-out filings | Planted errors |
|---|---|---|
| My checks | 108 | 2,268 |
| DQC rules | 108 | 756 (one line per filing, all 7 kinds) |
| AI only (qwen3-8b) | 108 | 216 (2 per filing, kinds balanced) |
| Combined (DQC or my checks) | 108 | 756 |

- **Caught means the same for every version:** it must flag the changed line itself, or a total that line feeds, and not do so in the
  unchanged filing. DQC must name that number in its message. The AI must name that line.
- Both catch rates are shown for every version. The "meant to cover" rate uses the lines **my** checks cover, which favours my checks. So the
  all-lines rate is the fair comparison between versions.
- The AI's 216 are part of DQC's 756, which are part of the 2,268. **The headline comparison uses only the 216 plus 108 that all four ran.**
- With about 31 errors of each kind there, that comparison is solid overall but rough by kind.
- DQC is reported twice: all rules, and only rules that compare numbers. In Phase 2 most DQC findings were about tagging,
  so counting them all would mark most filings as flagged. The list of number rules is fixed before the held-out run.
- On planted copies DQC runs only its number rules, to save time. 40 tuning copies are run both ways to prove nothing is lost.
- The AI sees the same three statements, both years, as text, and must name the line that is wrong. Its prompt is chosen on tuning only.
- In the combined version the AI can't raise or dismiss a flag, so it doesn't change these rates. Explaining is Phase 4.

## 6. What gets reported
- Both catch rates by kind and by actual size, with counts: caught, missed, wrongly Explained, Couldn't check, flagged in the wrong place.
- False alarms: filings with at least one Needs review out of all filings, and by check. Counted as flagged **before** any hand review;
  a second figure after reading each one is shown beside it.
- Explained, Explained: Math only, no note found, and Couldn't check are each counted on their own line.
- Results by industry and size, as counts only, because each group has 3 held-out companies.
- Planted and real results are never blended into one score.

## 7. Rules for the held-out set
- Tuning may fix general problems. Any change makes `checks-v2`, tagged before the held-out run, and is listed below.
- The held-out run starts once. The script records the checks' version first and refuses to start again. After a crash it
  continues where it stopped, with the same version.
- Nothing is changed because of held-out results. Problems found there go in the README as limitations.

## 8. Known weak points
- Only companies still listed today are in the draw, so failed ones are missing.
- "No known corrections" doesn't prove a filing is right.
- Planted errors change one number. Real mistakes often change several that still agree with each other.
- FinVerBench is a separate side test after this one, because DQC can't run on it.

## 9. Disk space
Before downloading, the program counts the zip, the size of its files if unzipped, and about 20 GB for up to 540 filings, their working
copies and the number summaries. It stops unless 50 GB would still be free. After the download it repeats this with the zip's exact unzipped size. The zip is read without unzipping it.

## Changes to this plan
**2026-12-23, before any Phase 3 download.** Asked for by the project owner:
1. "Caught" is defined, a wrongly Explained error is a miss, and Couldn't check is its own number.
2. Two catch rates: all lines, and lines the checks are meant to cover.
3. Error margins are calculated by company.
4. What happens when a group has fewer than 5 eligible companies.
5. A clear statement that the sample doesn't represent the average public company.
6. A disk space check that counts the unzipped files.

Details filled in at the same time: how a later correction is recognised, which original 10-K is used for a real correction, and that sizes are today's.

**2026-12-23, after the first selection run. No rule and no company has been changed.** The run is saved in `phase3/companies.csv`,
`phase3/corrected.csv` and `phase3/selection.json`. The SEC list it used has sha256 `164e2298d610562e...6be5fd`. Rerunning it from the saved files
gives identical files. Found when checking it:
- **The code doesn't match rule 5 or section 4 when a notice was filed the same day as the 10-K.** The plan says the notice comes after. The code also
  accepted the same day. Read strictly, 4 of the 60 corrected filings leave (Direct Digital, BLUM, Triller, Quality Industrial) and are replaced by the next in
  order. In the main list TMC joins, Altex leaves, and Evolution Petroleum moves from tuning to held-out. Waiting for a decision.
- 26 of the 69 companies dropped for a changed key number were dropped only because of a proxy statement, often a number typed in the wrong
  scale. That follows the rule ("in any filing"), but those aren't corrections.
- 573 companies had no filer size, only "emerging growth company", so newer companies are underrepresented.
- Some shell companies remain under other industry codes, and Empire State Realty Trust and its operating partnership are both in tuning.

**2026-12-23, date mistake fixed. No rule changed, and no company was picked or swapped by hand.**
- **Mistake:** `notices()` in `phase3/choose.py` counted a non-reliance notice filed on or after the 10-K's date. The plan says after.
- **Fix:** it now counts only notices filed on a later day (`>` instead of `>=`). Both sets use this one function.
- **Tests:** a notice from the day before, the same day and the day after, for both sets. The same-day test fails on the old code.
- **Old list:** kept in git at tag `phase3-list-1` (99c2069).

What changes, worked out from the saved files before the rerun:

| Set | Company | Change |
|---|---|---|
| Corrected | Direct Digital, BLUM, Triller, Quality Industrial | Leave. Their only notice came the same day as the 10-K |
| Corrected | Ispire, Capital City Bank, Genvor | Stay with the same 10-K. A later notice (2024-09-18, 2024-05-13, 2024-01-18) now qualifies them |
| Corrected | At least 4 more companies | Join, next in the hash order. Known after the rerun, because their number summaries aren't saved yet |
| Corrected | Companies after the first one that leaves | May move between tuning and held-out, because every third one goes to tuning |
| Energy and mining, Small | TMC | Joins tuning |
| Energy and mining, Small | Evolution Petroleum | Moves from tuning to held-out |
| Energy and mining, Small | Altex | Leaves |

The companies that join or leave the corrected set can also change the main list. The complete list of changes will be added here after the rerun.

**Related companies.** `phase3/related.py` compares every tuning company with every held-out one, using the saved SEC list. On the first list
(13,616 pairs):
- No parent and subsidiary were found across the two sets. No pair shares a joint filing, phone, address, tax number or former name.
- One pair shares an ownership filing: a 2011 passive-stake report (SC 13G) with ProShares Trust II (tuning) and U.S. Global Investors (held-out).
- Some share a director, officer or investment firm. The firms with stakes on both sides include Platinum Equity (Verra Mobility and Ryerson) and Apollo
  (Athene, Genco and Lucky Strike with Vistra). These reports can be many years old.
- Within tuning, Empire State Realty Trust and its operating partnership are closely related. Finding them shows the check works.
- Limit: it can't see a tie that never appears in the SEC list, such as a subsidiary named only inside a 10-K. It will be run again on the new list.

**2026-12-23, second list (`phase3-list-2`), after the rerun.** Every change comes from the date fix:
- With the old rule, today's saved SEC data still gives `phase3-list-1` exactly. With the fixed rule it gives the new list exactly, on two runs. The
  SEC list is the same file (sha256 `164e2298...`), and the only code difference is the `>` in `notices()`.
- Code written separately from the selection reproduces both sets, with no disagreements.

| Set | Company | Change | Why |
|---|---|---|---|
| Main | TMC | Joins tuning (Energy and mining, Small) | Its notice came the same day as its 10-K, so it no longer rules TMC out |
| Main | Evolution Petroleum | Tuning to held-out | TMC is earlier in the draw, so Evolution moves from 2nd to 3rd in the group |
| Main | Altex | Leaves | It moves from 5th to 6th, and a group takes 5 |
| Corrected | Direct Digital, BLUM, Triller, Quality Industrial | Leave | Their only notice came the same day |
| Corrected | Evolv, Paragon 28, Compass Diversified, Aerkomm | Join (Evolv and Aerkomm tuning, the other two held-out) | Next four that qualify in the hash order |
| Corrected | Ispire, Capital City Bank, Genvor | Notice date changes | The same-day notice no longer counts. A later one does |
| Corrected | Sezzle, ProShares Trust II, DSS, BioRestorative, Unusual Machines, Moatable, Arhaus | Tuning to held-out | They moved up when others left, and every third place goes to tuning |
| Corrected | Genvor, ABVC, Massimo, Juniata Valley, Capstone | Held-out to tuning | Same reason |

No main-list company joined the corrected set. Triller can now be in the main list but isn't reached: it is 1,387th in the draw, and its group filled at 449th.
Sizes are unchanged: 72 tuning and 108 held-out, plus 20 and 40 corrected. Insurance, Small is still filled with the same three companies.

**Related companies, repeated on the second list** (13,616 pairs):
- No parent and subsidiary were found across tuning and held-out. No pair across the sets shares a filing, phone, address, tax number or former name.
- ProShares Trust II and U.S. Global Investors, which share a 2011 passive-stake report, are now both in held-out.
- New shared people and investors come from TMC (one person each with Scandium International and Jones Soda) and Capstone's move to tuning (the investor BVF,
  with Rigel and Eledon). The ones listed for the first list through Platinum Equity and Apollo remain.
- Empire State Realty Trust and its operating partnership are still both in tuning.

**2026-12-23, before downloading any filing.** Details of the filings download (`phase3/filings.py`):
- It gets 536 filings: 240 10-Ks, 236 from the year before and 60 with corrected numbers. Four corrected companies have no 10-K for the year before
  (Ispire, Viveon Health, Capstone, Unusual Machines), so check 5 can't be done for them.
- When several later filings show a changed number, it takes the first one filed on or after the notice. If all came before the notice, it takes the first.
- **Found while building it:** for 8 of the 60 corrected companies, every filing with a changed number came before the notice, so that notice can't have caused
  the change. Held-out: Goosehead, BestGofer, Visium, U.S. Global Investors, BioRestorative, Globaltek. Tuning: Brownie's Marine, Capstone.
  BioRestorative's 10-K/A came one day before its notice, so it is probably a real correction. The others may be reclassifications or unrelated
  corrections. The rule only says "later" than the original, so the list follows it and hasn't been changed. How to report these 8 is to be decided before testing.

**2026-12-23, after the filings download, before any check was run on a Phase 3 filing.**
- **Decision by the project owner:** the 8 corrected filings whose changes all came before the notice stay in, and their results are reported separately.
- **Labels for all 60 corrected filings.** These definitions were written before looking at the numbers, and the labels are locked before any check runs:

| Label | Meaning |
|---|---|
| Real correction | A later filing says there was an error in the original (restated, revised or amended to fix it), and that error changed net income, total assets, equity or operating cash flow for that year |
| Not a correction | Something else explains the change: a reclassification, discontinued operations, a new accounting rule, a merger or stock split, or the two numbers measure different things |
| Unclear | The saved filings don't say why it changed, or the reasons can't be told apart |

  Only the filings' own words and numbers are used. No check result is looked at. Labels are in `phase3/labels.csv`, each with a source link.
- **Labels locked** (`phase3/labels.csv`, tag `phase3-labels-1`), before any check was run on a Phase 3 filing: 48 real corrections (33 held-out, 15 tuning),
  7 not corrections and 5 unclear. Only real corrections count toward the catch rate on real errors. The 8 whose changes came before the notice are shown on their own line.
- **Missing from the download:** three tuning companies (InterGroup, Basanite, QDM) attached no machine-readable data to their earlier 10-K, so check 5 can't
  be done for them. Two held-out filings (the earlier 10-Ks of eHealth and BioRestorative) hit a temporary SEC error and need the download run again.

**2026-12-23, details filled in before the first tuning run:**
- A plant changes one tagged number everywhere the filing uses that same tag. Another printed copy of the number stays right. DQC copies will be changed the same way.
- An error counts as Couldn't check if every comparison using the line was Couldn't check, or if the line is meant to be covered but no comparison could use it.
- The tuning plants are saved in `phase3/plants-tuning.csv` on the first run and reused, so every later run is scored on the same errors.
- Real corrections are grouped by `phase3/groups.py`: it compares how much each total and its parts changed, using only totals made of the same lines in both filings.
- `phase3/tune.py` stops if anything asks for a filing outside the tuning set.

**2026-12-23, `checks-v2`, after tuning.** The starting score of `checks-v1` was saved first (tag `phase3-tuning-start`). It flagged 30 of the 72 tuning
filings with no known corrections. Every flag was treated as our mistake until the filing's own pages showed otherwise. No rule names a company.
The first 10 companies give the same results under both versions. Each change has a test, most with a case where a real error must still be caught.

| Check | General cause fixed |
|---|---|
| 2 | Lines printed for a controlled entity are added, a line listed twice is counted once, and a part that isn't printed is left out |
| 2 | A sign reversed in the company's own rule is read as printed, but only if the plain reading fails in every year |
| 2 | A rule borrowed from another section that never fits is Couldn't check, not a flag |
| All | Rounding allowance: four standard deviations when that is less than the worst case, which let errors hide in long lists |
| 1, 2, 5 | A restated quarter in the balance sheet data is no longer read as a year end |
| 3 | A second tag for noncontrolling interests, and one printed net income line is compared even if the two statements tag it differently |
| 4 | Exchange rate lines and cash of discontinued operations printed outside the change in cash, closing cash printed once, cash of controlled entities |
| 4 | New comparisons: cash lines listed again under the cash flow statement |
| 5 | Reverse splits and splits stated in words, the first filing to round to thousands, last year's data missing its thousands, opposite tag signs |
| 5 | New subtotals are looked through, a dropped line folded into another is recognized, both sides of the balance sheet grossed up equally |
| 5 | Restatements, new accounting rules and discontinued operations the filing describes. A quote isn't enough: every subtotal using the line must add up in both filings |
| 5 | A new line whose tag last year's notes used for a very different amount (off by more than half) is Couldn't check |

Tried and removed because they hid real differences or planted errors: matching a changed line to any dropped line with the same amount, reading signs as printed
in a single year, and letting an entity's line borrow its total's proof.

**11 of 72 are still flagged.** Ten show a difference in the filing itself. "No known corrections" doesn't mean no inconsistencies.

| Company | What the filing shows |
|---|---|
| Basanite | 2022 net loss is 4,971,799 on the income statement and 7,971,799 in the cash flow and equity statements |
| AltEnergy | 2022 financing lines add up to 163,257, but the total printed is 162,257. 2022 net income also changed from last year's filing, with no reason found |
| Lakeland | 2024 operating cash flow is 10 thousand off its lines. Two tags have a sign that doesn't match the page |
| Solitron | 9 thousand moved from financing to operating cash flow with no reason given. The tax benefit's tag has the wrong sign |
| CareView | 2022 operating expenses moved between lines, and other lines changed, with no reason given |
| PAMT | 1.48 million moved from equipment to a business purchase, and taxes paid changed, with no reason given |
| American Ocean Minerals | A 403,007 director pay line for 2022 is now blank |
| Consolidated Water | Shares issued for services in 2022 changed from 521,016 to 877,298 |
| Fortitude Gold | Other current liabilities for 2022 changed by 3 thousand with no reason given |
| VitaNova | Taxes paid for the earlier year changed from none to 3,880 |
| Athene | Ours: its balance sheet mixes entity lines in ways the checks can't fully read, so its disclosed accounting change isn't confirmed |

These are tuning scores. The checks were adjusted on these same filings, so the held-out score will probably be lower.

**2026-12-23, DQC details, before any DQC result on a Phase 3 filing.**
- The number-comparing rules are in `phase3/dqc-number-rules.csv`: 36 of the 174 rule groups, chosen from the rules' own wording. A rule is in if it compares
  a reported number with another number, a sum, or a limit such as "can't be negative". Rules about tags, labels, dates or missing items are out.
- A DQC finding counts as catching a planted error only if it isn't in the unchanged filing, and its message names the changed line, or a total it feeds, together with that line's number.
- The DQC rules have no 2022 edition, so one corrected tuning filing that uses 2022 tags can't be run.

**2026-12-23, `checks-v3`, after a closer look at the 11 filings `checks-v2` still flagged.** Each flagged number was compared with the printed pages of both
years' filings. Labels, reasons and source links are in `phase3/flags-tuning.csv`: 8 real inconsistencies in the filing, 3 our mistakes (Fortitude Gold,
American Ocean Minerals, Athene), 0 can't tell. "Real" means the printed numbers disagree, not which one is right or why. Lakeland and Solitron each had a
real difference and a second flag that was ours. The table above is from before this review. No rule names a company.

| Check | General cause fixed |
|---|---|
| 5 | **Wrongly explained:** a general "reclassified" sentence no longer explains a change that goes along with a change in total equity or net income, because moving amounts between lines can't cause that. Found in AltEnergy, whose equity change had been called Explained |
| 5 | A change is followed through every total it passes, so a line folded into another section is recognized |
| 5 | A renamed line is matched by its tag and amount before its wording, and a figure rounded to thousands can match the exact one (within 500, and only from 100,000 up) |
| 5 | A disclosed accounting change is also confirmed when the changes in a line, its total and the total's other parts agree. Lines split by entity under names that changed are left out of that sum |
| 5 | Part of a line that the filing says it changed, with no sum to confirm the part, is Couldn't check |
| 5 | The same amount with the opposite sign counts as a match only if both filings' own pages print it the same way, with or without brackets |
| 2 | Printed signs are used if they work in every year. Before, only if the plain reading failed in every year |

The first version of the last rule accepted printed signs from a single year. That had been tried and removed before `checks-v2` because it hid planted errors, so
it was tightened before any planted error was scored.

**Tuning scores, before and after** (72 filings with no known corrections; the same planted errors every time):

| | checks-v1 | checks-v2 | checks-v3 |
|---|---|---|---|
| Filings flagged | 30 | 11 | 8 |
| Planted errors caught, all lines | 421 of 463 (91%) | 438 (95%) | 438 (95%) |
| Missed / Couldn't check, all lines | 35 / 7 | 18 / 7 | 18 / 7 |
| Planted errors caught, covered lines | 421 of 456 (92%) | 431 (95%) | 431 (95%) |
| Missed / Couldn't check, covered lines | 28 / 7 | 18 / 7 | 18 / 7 |
| Prior-year 5%, all lines | 65 of 68 | 64 | 64 |
| Prior-year 5%, covered lines | 59 of 60 | 59 | 59 |
| Wrongly Explained | 0 | 0 | 0 |

- Between v2 and v3 the result of every single planted error is the same, and so are the first 10 companies' results.
- All 8 filings still flagged show a real inconsistency. Lakeland's flag also still includes one line that is our mistake (financing cash, 11,328 thousand):
  its data has a reversed sign in one year only, and forgiving that is the rule that hid planted errors.
- These are tuning scores on filings the checks were adjusted to, so the held-out score will probably be lower.

**2026-12-23, AI-only timing on four tuning filings** (engine `llama.cpp-win-x86_64-vulkan-avx2@2.90.0`, qwen3-8b, 8,192 tokens of context). The filings run
from short to the longest, each unchanged and with one planted error. Results are in `phase3/ai-timing.json`.

| Mode | Seconds a filing | 324 held-out filings | Answers |
|---|---|---|---|
| Quick | 12 to 57 | about 2.1 to 2.8 hours | 8 of 8 answered. 0 of 4 planted errors caught. A line was wrongly named in all 4 unchanged filings |
| Thinking | 446 to 624 | about 35 to 47 hours | 0 of 8 answered: every one ran out of room before finishing |

- The planted number did reach the model each time. It named the same line with and without the error.
- Four filings are enough to estimate time, not accuracy. Thinking mode's hours are a minimum, because no answer was finished.
- Thinking mode isn't usable here as set up. The held-out run must use the same engine version as the final tuning run.

**2026-12-23, how many filings each `checks-v3` change affected.** Each change was switched off alone (from v3) and on alone (from v2), on 102 filings: the
72 tuning, the 20 corrected tuning and the first 10. "Affected" means any comparison's label or difference changed either way. No planted errors were rerun
for this; v2 and v3 give the same result on all 576.

| Change | Filings affected | Which |
|---|---|---|
| Follow a change through every total | 3 | Fortitude Gold, AltEnergy, Genvor (the last two only together with the next change) |
| A change in total equity or net income is never "moved between lines" | 2 | AltEnergy, Genvor |
| Printed signs used if they work in every year | 2 | Solitron, Fintech Scion |
| Match a renamed line by tag and amount before wording | 1 | American Ocean Minerals |
| Rounded to thousands matches the exact figure | 1 | American Ocean Minerals |
| Accounting change confirmed when line, total and other parts agree | 1 | Athene |
| Part of a disclosed changed line is Couldn't check | 1 | Athene |
| Part of a line printed in full isn't tied to totals | 1 | Athene |
| Opposite sign matches if both pages print it the same way | 1 | Lakeland |
| Real gap measured with the printed signs | 1 | Lakeland |

**Seven of the ten changes affected a single filing.** The rules are worded generally and name no company, but tuning can't show that they help anywhere else.
Each of the three flags cleared since v2 was cleared for one company, so 11 to 8 is not evidence of a general improvement.

**2026-12-23, fixed before the held-out run, at the project owner's request.** No held-out filing has been opened. Written before the AI's retry was run.

### Two types of real inconsistency, reported separately
| Type | Meaning | Evidence |
|---|---|---|
| Numbers contradict each other | Two numbers printed in the same filing should agree and don't (checks 1 to 4), like Basanite | Stronger: the filing disagrees with itself |
| Changed with no note found | Last year's number isn't the one printed in last year's filing, and no explanation was found (check 5), like CareView | Weaker: there may be a good reason that isn't stated, or that I missed |

The type follows from the check that raised the flag, so it can't be chosen after seeing a result. If reading a changed number also turns up a contradiction,
that is written in the reason, but the flag stays in the weaker type.

### How held-out flags are judged
1. **When:** after the held-out results are saved and their fingerprint is committed. Judging can't change a result, a check or a rule.
2. **What:** every individual flag from checks-v1, v2 and v3 on the 108 filings with no known corrections. The three lists are merged, a comparison flagged by
   more than one version is judged once, and the list doesn't say which version raised it.
3. **Only the filings' own pages count:** the 10-K and last year's 10-K. The company's data tags alone never prove anything.
4. **Both printed numbers are quoted for every flag,** with the line, the period, where each is printed, the difference and a link. If either number can't be
   found on a page, the label is can't tell.

| Label | Needed for it |
|---|---|
| Real | The two printed numbers disagree by more than rounding, they are for the same item, period and unit, and nothing in the two filings explains it |
| Our mistake | The pages agree; or a note explains the difference; or the page shows that a line was renamed, split or folded into another and the amounts agree; or the two numbers measure different things; or it is rounding |
| Can't tell | Anything else, including any doubt between the other two |

5. **Looking for a note:** both filings are searched for the line's name, both numbers, the difference, and the words reclassified, restated, revised, corrected,
   recast, conform, adopted, accounting standard, discontinued, immaterial and rounding. Every hit is read.
6. **Amounts that moved between lines that kept their names,** with no note, are real (CareView's expenses). If a line was split, renamed or folded in and the
   amounts agree, it is our mistake (Fortitude Gold).
7. **Can't tell counts as a false alarm.** So does any flag left without a label.
8. The judge is Claude, which also wrote the checks. So every flag is published with its quotes and links, and the project owner can overrule any label. Both the
   first label and the change are shown.

### False alarms, two ways
- **By filing:** flagged filings with no real flag, out of all filings. Beside it: filings with a contradiction, filings with only unexplained changes, and filings
  with at least one false flag.
- **By flag:** flags that aren't real, out of all flags, and per 1,000 comparisons made. One cause can raise many flags in a filing, so error margins
  are calculated by company.
- The count of flagged filings before any judging is still reported first.

Tuning set, judged flag by flag with these rules (`phase3/flags-tuning-each.csv`, `phase3/false-alarms-tuning.txt`):

| | checks-v1 | checks-v2 | checks-v3 |
|---|---|---|---|
| Flagged filings, of 72 | 30 | 11 | 8 |
| With numbers that contradict each other | 2 | 3 | 3 |
| Only changed with no note found | 5 | 5 | 5 |
| **False alarms by filing** | 23 (32%) | 3 (4%) | 0 (0%) |
| Individual flags | 300 | 50 | 40 |
| Contradict / changed with no note | 3 / 13 | 4 / 13 | 4 / 13 |
| **False alarms by flag** | 284 (95%) | 33 (66%) | 23 (57%) |
| False flags per 1,000 comparisons | 22.7 | 2.6 | 1.8 |

- **Third correction, 2026-12-24: CareView's deferred installation costs are our mistake too,** so the table above now has one more. Last year's line "Other assets 54,474" was split into
  38,080 and the 16,393 added here. Two subagents who judged the tuning flags blind both found it. They agreed with each other on all 40 flags, and with my labels on the other 39.
- **Second correction, 2026-12-24: 16 of AltEnergy's flags are our mistake, not real.** The table above is corrected. It first said 273 (91%), 22 (44%) and 6 (15%) false by flag.
  The filing says errors in its warrant liabilities "led to the restatement" of its 2022 10-K, which explains the 951,000 behind all 16. I had written "No restatement note",
  because I searched for "restated" and not "restatement". The AI's trial found the sentence. False alarms by filing don't change: AltEnergy also has lines that contradict each other.
  The other five companies with unexplained changes were searched again with a wider list of words, and nothing else was found. The held-out judging sheet already looks for
  "restatement". The frozen checks can't see this sentence, because they skip any that mention a material weakness. That stays as it is and is a known limit.
- **Correction:** I had reported one remaining mistake in v3, in Lakeland. Judged flag by flag there were 6 of 40, in 3 filings: Lakeland 1, CareView 1 (now 2) and AltEnergy 4 (now 20, see above).
  They are lines that were split or renamed, plus Lakeland's reversed sign. The checks stay as they are.
- Only v3's 40 flags were judged one by one here. A v1 or v2 flag counts as real only if the same comparison was judged real in v3, so theirs may be slightly too high.
  In the held-out run all three versions' flags are judged.
- Contradictions: Lakeland, Basanite and AltEnergy. Only changed: Solitron, CareView, PAMT, Consolidated Water and VitaNova. Two of the changed numbers also
  disagree with the filing's own notes: PAMT's business purchase (65,797 against 64,317 thousand) and CareView's installation costs (51,833 against 35,440, since corrected).

### Frozen versions
- **checks-v3 is the main version. checks-v1 and checks-v2 are scored beside it in the same held-out run.** All results for "my checks" and "combined" use v3.
- No more changes to the checks before the held-out run, whatever is found. `phase3/frozen.json` holds a fingerprint of each version's files.
- `phase3/frozen.py` runs each version from its tag, not from the working copy, and stops if a tag was moved. Run this way on the
  tuning set, each version gives exactly its saved results, planted errors included (92 filings each).

### The AI's one retry
**Why thinking ran out of room.** From the saved text of its 8 runs:
- It writes out every sum by hand. About 1,250 of the 4,000 tokens were single digits, because this model reads and writes numbers one digit at a time.
- It doubts itself and starts again: 9 to 16 times in each run, sometimes copying the same lines again.
- It also checked last year's totals, which can't contain the error.
- Nothing made it stop and answer. Athene also ran into the 8,192-token limit for the statements and the answer together.

**What changes, for both modes:** a compact table with only the lines that have numbers, no commas or indents; a one-word answer (a line code or NONE); and instructions to do
each sum once and leave last year's sums alone. **For thinking:** at most 3,000 tokens, after which it has to answer with what it has.

**How it is scored,** fixed before running it:
- 14 tuning filings in hash order, two of each kind of error, without the four used in the first try. Each is run unchanged and with its error, in both modes.
- Caught means it names the changed line, or a total it feeds, and didn't name that line in the unchanged filing. Naming any line in an unchanged filing is a false alarm.
- **The better setup has the most (errors caught minus false alarms).** A tie goes to fewer false alarms, then to the faster one. It is locked in `phase3/ai-setup.json`,
  whatever it scores. There is no second retry.
- 14 filings are few, so this only picks a setup. It isn't an accuracy result.


**2026-12-23, during the AI's retry.** The time limit for one answer went from 20 to 60 minutes, because the model had slowed to 2.4 tokens a second (6 to 9 earlier
that day) when part of it no longer fit on the graphics card. The prompt, the 3,000-token limit, the filings and the rule are unchanged. Quick mode's 14 filings were already finished.

**2026-12-24, before thinking mode finished.** 11 of its 14 filings were done, and no setup was locked. Two rules, at the project owner's request:

*Unfinished filings.* Thinking mode gets 4 hours in total, not counting pauses. A filing it hasn't finished by then counts as "no answer": not caught, and no false alarm.

*How many held-out filings the AI gets* (`phase3/ai_heldout.py`):
1. The time for one call is the average over the 14 filings or over the last 3, whichever is slower, because the model's speed changes from day to day.
2. If all 324 calls fit in 8 hours (one night, finished before the 8:30 AM pause), all 108 filings run.
3. If not, as many filings run as fit in 8 hours, with 3 calls each: one unchanged and two with a planted error.
4. They are random but balanced: every industry and size group gives one filing before any group gives a second. Groups and filings are in hash order, with the same seed as before.
5. The two errors go through the 7 kinds in turn. A kind that rounding leaves unchanged is replaced by the next one.
6. The list is saved and committed before the held-out set is opened. It can't be made longer or shorter afterward. If a night isn't enough, the run continues the next night.
7. My checks and DQC still run on all 108 filings. The four-way comparison uses only the filings and errors that all four ran, so a smaller list makes its error margins wider.

**2026-12-24, the retry's result: thinking mode is locked** (`phase3/ai-setup.json`). It used 78 of its 240 minutes and no filing was left unfinished.

| 14 tuning filings | Quick | **Thinking (locked)** |
|---|---|---|
| Planted errors caught | 0 of 14 | 3 of 14 |
| False alarms in unchanged filings | 11 of 14 | 11 of 14 |
| Caught minus false alarms | -11 | **-8** |
| Runs with a readable answer | 28 of 28 | 26 of 28 |
| Seconds a run, average (range) | 26 (7 to 42) | 154 (94 to 364) |

- Neither mode is useful as a checker: both name a wrong line in most unchanged filings. Thinking won only because it caught 3 errors, and 14 filings can't show
  that it is really better.
- All 28 thinking runs hit the 3,000-token limit and had to be made to answer. None finished by itself. Neither unreadable answer was a false alarm: RPC and Moderna, both unchanged.
- Caught: Global Water Resources (1%), TPG Mortgage Investment Trust (wrong year) and Cypherpunk (wrong sign).
- The first 11 filings took about 103 seconds a run (21 tokens a second). The last 3 took about 338 (9 tokens a second), because part of the model again
  didn't fit on the graphics card. The settings were the same.

**Held-out size, by the rule above:** at 338 seconds a run, all 324 runs would take 30.5 hours. **So the AI gets 28 filings, 84 runs, 7.9 hours**
(`phase3/ai-heldout.csv`: names and error kinds only; no held-out filing was opened). At the faster speed the same 84 runs would take about 2.4 hours.
- With 28 filings the margins are wide: if 0 were falsely flagged, the real rate could still be up to 12%.
- No group gives more than one filing, so 8 of the 36 groups aren't in the AI's list.

**2026-12-24, the held-out runner and its scoring, written before the held-out set is opened** (`phase3/heldout*.py`). Tested on tuning filings and made-up data only.

- **The run needs the project owner's approval,** recorded by `python -m phase3.heldout approve`. Without it no held-out filing can be opened. It starts once, continues after
  a stop, and refuses if any file it uses has changed.
- **Order:** planted errors are drawn and saved, real corrections are put in groups, then the checks, the AI and DQC run. The results' fingerprint is committed before any flag is judged.
- **Which corrections the checks could have seen** is decided by the runner itself, before any check runs, with the same code as in tuning (`phase3/groups.py`).
- **A DQC finding counts as new only if the unchanged filing doesn't have it.** The first scorer compared the exact wording, so an old finding whose amounts moved with the
  planted error counted as a catch. Section 5 above says it isn't one. The held-out score uses the corrected rule, which was written after seeing 14 tuning copies and can only
  lower or keep DQC's score there. The report also prints the count by the first rule. Two smaller fixes: DQC's changing word order is ignored, and a line can be named by
  the taxonomy's own name as well as its tag, which can raise DQC's score.
- The search for notes skips numbers with fewer than three digits, because they match almost anything. The judge looks for those by hand.
- **Known weakness in the frozen checks, not changed:** "amended and restated", as in a company's certificate of incorporation, can be taken as a note about restated numbers.
  In AltEnergy's filing two such quotes back an "Explained" that they have nothing to do with. This can wrongly turn a flag into Explained.
- While the scoring was being built, two rows of the locked label list were printed. They name two held-out corrected companies and their labels, not a filing or a result.

**2026-12-24, DQC on the tuning set** (`phase3/dqc-tuning.txt`). All 172 runs are done. One corrected filing uses 2022 tags, which the DQC rules don't cover.

| Tuning filings | checks-v3 | DQC, number rules | Both |
|---|---|---|---|
| Planted errors caught, the same 40 | 38 | 33 | 38 |
| Filings with no known corrections that were flagged, of 72 | 8 | 24 | 28 |

- DQC with all its rules flags 70 of 72. Its flags haven't been judged, so they aren't called false alarms. The checks were tuned on these filings and DQC wasn't, so this isn't a fair race.
- By the first scorer's count DQC caught 34 with only the number rules. One of those repeats a finding the unchanged filing already has.
- **Running only the number rules:** 37 of 40 copies gave the same findings as with all rules. The other three differ only in rule 0118,
  and once the ordering below is fixed they match too. So nothing is lost by leaving out the other rules on planted copies.
- **Rule 0118 depends on chance.** Python shuffles its internal ordering at every start, and this rule's findings change with it. On the three copies, orderings 0, 1 and 2 gave PAMT
  2, 2 and 0 findings, Quad 1, 0 and 1, and Empire State 1, 0 and 0. Two other copies never changed. The same ordering gave the same findings both times.
- **It depends on more than that.** With ordering 0, the folder's name and whatever ran earlier in the same start can still change rule 0118's findings.
- **Fixed for the held-out run:** every DQC start uses ordering 0, one copy per start, and the same folder name for all of a filing's copies. DQC's rules aren't touched.
  On the three copies above ordering 0 gives DQC every finding, so the choice favors DQC there.
- **DQC's score therefore carries some luck that its error margins don't show.** On 54 tuning copies of 8 filings, two equally fair ways of running the same rules
  caught 39 and 35. That will be said beside its held-out score.
- **Tried and dropped: several copies in one start,** to save time. 6 of the 54 copies gave other findings than on their own, all in rule 0118, so it isn't used. Instead the fixed
  40-second wait between starts is replaced by a check of free memory, which changes nothing in the results. A run with only the number rules was measured at 1.5 GB at most.
- **Repeatable now:** the runner's own DQC step ran 40 copies of 6 tuning filings twice, including the three that had changed. All 40 gave the same findings both times.
- **Time for the held-out run:** planted copies about 3.2 hours (756 at 15.4 seconds), DQC on the 108 unchanged and 40 corrected filings about 2 to 3 hours, the AI 2.4 to 7.9 hours
  depending on the model's speed that day, and the checks some minutes. About 8 to 14 hours, with a pause from 8:30 to 9:30 AM.
- Two findings that differ only in moved punctuation now count as the same one.

**2026-12-24, the project owner approved the single held-out run, with these rules added before it started.** No held-out filing had been opened by any check.

- **Downloads:** eHealth's and BioRestorative's year-before filings arrived on the second try. Nothing was replaced. Unusual Machines has no 10-K for the year before,
  so its check 5 is Couldn't check. The download log's three problems are tuning filings without machine-readable data, known since tuning.
- **Nothing changes once it starts:** the checks, the prompt, the judging and the scoring are all in the run's fingerprint. The run, the judging sheet and the scores refuse if one of them changed.
- **Crashes:** the run continues from its saved filings. Every start, pause, crash and end is written to `phase3/heldout-events.txt` (`phase3/heldout_watch.py`).
- **Wider search for a reason:** restatement, revised, reclassified, correction, material weakness, misstatement and error are now all searched for in both filings before a flag can be real.
- **Every flag is judged twice.** The second judging is by separate copies of Claude that get the sheet, the quotes and the rules, but not the first labels, in another order. They are the
  same model as the first judge, so agreement shows that the rules were applied steadily, not that the labels are right.
- **If the two disagree, the flag is can't tell,** which counts as a false alarm. How often they disagree is reported.
- **10 random flags go to the project owner with their links before any score is counted or shown.** They are drawn by the results' own fingerprint from checks-v3's flags,
  and from the other versions only if v3 has fewer than 10.
- **Wrong individual flags stand beside the false alarms by filing wherever either one appears.**

**Log of the held-out run, 2026-12-24.** Written while it was running, before any flag had been judged or any score counted.

- **Two filings can't be read by the checks:** ProShares Trust II and Quest Patent Research, both from the corrected set. All three versions stopped with "IndexError: list index out of range".
  The run went on with the other filings. Nothing is fixed or replaced, because the checks are frozen. Both count as "couldn't run", never as "not flagged", and are named in the results.
- **The judges' instructions came after the start.** The run began at 7:46 AM. `phase3/judge-brief.md` was first committed at about 7:51 (48ce7b7), and its section "Unclear cases" at about 7:55 (83b457b),
  after a trial on tuning flags. By then the first version of the checks had saved held-out results, but nobody had looked at them. The file isn't in the run's fingerprint. The rules above and the
  scoring code were locked before the start and haven't changed.
- **Planned pause:** 8:30 to 9:32 AM for the forecaster. The run continued by itself from its saved filings.
- **AI answers were seen early:** while checking progress, Claude saw the AI-only version's results for the first 12 filings in the run's log. They aren't flags to judge, and nothing was changed or counted.
- **The section "Unclear cases" stays.** The project owner was told that it was written after the start and left the choice to Claude. Claude kept it, because it comes only from tuning flags and settles
  cases that both rounds of trial judges found unclear. Both rounds of held-out judging get `phase3/judge-brief.md` as committed in 83b457b, and it doesn't change again.
- **2026-12-24, 2:39 PM: the PC was turned off for the day** during the AI step, with 26 of 28 AI filings saved. The run was resumed on 2026-12-25 from the saved filings, after checking that the locked
  files and the AI engine were the same. The filing in progress continues from its last saved part. Checking on the run showed Claude more of the AI-only version's results, again without counting them.
- **2026-12-25, 7:02 AM: the run finished** with every step complete, and its fingerprint was committed (edc7ef7) before the judging sheet was made.
- **Judging:** 341 flags from the three versions together. Code marked 2 as can't tell, because a number isn't on a page. 32 subagents judged the other 339, 16 in each round, all with the same text.
  Neither round saw the other's labels. One judge in the first round cut long search hits for ONE Gas at 380 characters, so the ends of a few went unread. Each round was committed before the two were combined.
- **Claude has seen the judges' own reports,** which count labels by company. No score was counted before the project owner got the 10 random flags in `phase3/heldout-check-10.md`.

## Held-out results, 2026-12-25

The full tables are in `phase3/heldout-results.md`, and every flag with its quotes and both labels is in `phase3/heldout-flags.md`. The sample takes equal numbers from each industry and size, so it
doesn't represent the average public company. Not an audit opinion or investment advice.

**Can it catch real errors without raising false alarms on filings with no known corrections? It catches most planted errors, but it raises too many false alarms.**

| 108 filings with no known corrections | checks-v1 | checks-v2 | checks-v3 (main) |
|---|---|---|---|
| Filings flagged | 44 (40.7%) | 30 (27.8%) | 28 (25.9%) |
| **False alarms by filing** | 37 (34.3%) | 24 (22.2%) | **22 (20.4%, range 14.8% to 25.9%)** |
| **Wrong individual flags** | 299 of 324 (92.3%) | 88 of 95 (92.6%) | **100 of 108 (92.6%, range 83.6% to 97.4%)** |
| Real flags: contradict each other / changed with no note found | 0 / 25 | 1 / 6 | 2 / 6 |
| Planted errors caught, all lines | 1,876 of 2,087 (89.9%) | 1,903 (91.2%) | 1,903 (91.2%) |
| Planted errors caught, lines the checks are meant to cover | 1,869 of 2,032 (92%) | 1,896 (93.3%) | 1,896 (93.3%) |

- **Much worse than on the tuning filings.** There v3 had false alarms in 0 of 72 filings and 23 of 40 wrong individual flags. The fixes made while tuning fitted those filings better than new ones.
  The held-out numbers are the ones to quote.
- **Where v3's wrong flags come from:** 88 of the 100 are from check 5, which compares with last year's filing, and 12 from checks 1 to 4. One company, Purple Innovation, has 32 of them.
- **v3 also dropped flags that were labelled real:** v1 had 25 and v3 has 8. 18 of the 19 that v3 no longer raises are DigitalOcean's.
- **The two judgings disagreed on 2 of 339 flags (0.6%).** Those two count as can't tell. All judges are the same AI model, so this doesn't show that the labels are right. The project owner was given
  10 random flags to check and asked for the scores without reporting labels of their own. Both judges had called all 10 our mistake.

| Other versions | Unchanged filings flagged, before any judging | Planted errors caught, all lines |
|---|---|---|
| checks-v3, same errors as DQC | 28 of 108 | 644 of 708 (91%) |
| DQC, number rules | 43 of 108 | 606 of 708 (85.6%), with some luck: two fair ways of running it caught 39 and 35 of 54 on tuning copies |
| v3 and DQC number rules together | 54 of 108 | 662 of 708 (93.5%) |
| AI only | 22 of 28 | 13 of 55 (23.6%) |

DQC's and the AI's flags weren't judged one by one, so they have no false-alarm rate, by filing or by flag.

- **Filings with real corrections:** only 4 count as a real correction of the kind the checks test. v3 caught 2 of them (50%, range 6.8% to 93.2%). It flagged a third only through check 5, which isn't a catch,
  and couldn't read the fourth. Four filings say little either way.
- **ProShares Trust II and Quest Patent Research couldn't be read** by any version of the checks.
- **The held-out set is used up.** If the checks change because of these results, they need new filings for a fair test.

**2026-12-25: the project owner approved Phase 3** with these results. The checks stay as they are in checks-v3 until the owner decides what comes next.
