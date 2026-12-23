# Phase 3 test plan

Written 2026-12-23, before any Phase 3 filing was downloaded. The checks are frozen at git tag `checks-v1` (3d55e74).
Changes to this plan after today are listed at the bottom with a reason.

## 1. How companies are chosen
1. **Start list:** the SEC's list of companies with tickers, as cached on 2026-12-23. One row per company.
2. **Removed first:** the 10 Phase 2 companies (and Exxon's old registrant) and the 43 FinVerBench companies.
3. **Order:** sorted by a hash of the frozen commit id and the company's SEC number. Nobody picks it. The result is
   `phase3/draw_order.csv` (7,925 companies; FinVerBench's 43 are skipped when reached).
4. **Eligible:** files 10-Ks as an operating company, filed one between 2024-01-01 and 2024-12-23 with inline XBRL, and
   filed one the year before. Blank-check companies (SIC 6770) and asset-backed issuers (6189) are out.
5. **No known corrections:** no 8-K Item 4.02 and no 10-K/A that changed statement numbers for that year. Also out if net
   income, total assets, equity or operating cash flow for that year was later reported differently.
6. **Groups:** 12 industries x 3 sizes = 36 groups. Go down the order and take the first 5 eligible companies in each.
   If a group runs out, take the next size in the same industry and record it.
7. **Split:** in each group, the first 2 go to tuning and the next 3 to held-out. The final list is committed before any
   filing is opened.

**Sizes** are the SEC's filer categories: large accelerated, accelerated, non-accelerated.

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

How sure the held-out results can be (95% range, treating filings as independent):

| If we see | The true rate is likely |
|---|---|
| 0 of 108 filings falsely flagged | 0% to 3.4% |
| 5 of 108 | 2% to 10% |
| 80% of 324 errors of one kind caught | 75% to 84% |
| 50% of 324 | 45% to 55% |

Errors in the same filing aren't independent, so reported ranges will resample whole companies and be somewhat wider.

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
- **Caught** means a Needs review that the unchanged filing doesn't have. Also reported: how often the flag includes the wrong number.

## 4. Real corrected filings
- 8-K Item 4.02 (and 10-K/As) only find the companies. Corrected numbers come from the later 10-K/A or 10-K.
- Originals must be filed on or after 2023-07-01, so DQC has rules for them. If more than 60 qualify, the same hash order picks.
  Companies are split 1 to 2 between tuning and held-out, and none is also in the other groups.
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

- The AI's 216 are part of DQC's 756, which are part of the 2,268. **The headline comparison uses only the 216 plus 108 that all four ran.**
- With about 31 errors of each kind there, that comparison is solid overall but rough by kind.
- DQC is reported twice: all rules, and only rules that compare numbers. In Phase 2 most DQC findings were about tagging,
  so counting them all would mark most filings as flagged. The list of number rules is fixed before the held-out run.
- On planted copies DQC runs only its number rules, to save time. 40 tuning copies are run both ways to prove nothing is lost.
- The AI sees the same three statements, both years, as text, and must name the line that is wrong. Its prompt is chosen on tuning only.
- In the combined version the AI can't raise or dismiss a flag, so it doesn't change these rates. Explaining is Phase 4.

## 6. What gets reported
- Catch rate by kind and by actual size, with counts: caught, missed, Couldn't check.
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

## Changes to this plan
None.
