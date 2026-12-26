## Phase 3 results: held-out set

> **This sample does not represent the average public company. It takes equal numbers from each industry and size, so every result describes these filings only.**

### Unchanged filings flagged, before any judging

This sample does not represent the average public company. It takes equal numbers from each industry and size, so every result describes these filings only.

Fingerprint of the results: 1b6c1f935f66c5f8688b599bd44db338f01d72155ac75592945287c263aeb94d

| Version | Filings flagged | Share | 95% range | No answer | Couldn't run |
|---|---|---|---|---|---|
| checks-v1 | 44 of 108 | 40.7% | 33.3% to 48.1% | 0 | 0 |
| checks-v2 | 30 of 108 | 27.8% | 21.3% to 34.3% | 0 | 0 |
| checks-v3 | 28 of 108 | 25.9% | 20.4% to 31.5% | 0 | 0 |
| DQC, all rules | 103 of 108 | 95.4% | 91.7% to 98.1% | 0 | 0 |
| DQC, number rules | 43 of 108 | 39.8% | 32.4% to 47.2% | 0 | 0 |
| Combined, all rules | 104 of 108 | 96.3% | 93.5% to 99.1% | 0 | 0 |
| Combined, number rules | 54 of 108 | 50% | 42.6% to 57.4% | 0 | 0 |
| AI only | 22 of 28 | 78.6% | 60.7% to 92.9% | 2 | 0 |

- Flagged means at least one Needs review, a DQC finding, or a line named by the AI. A filing that couldn't run stays in the total.

### Individual flags, before any judging

| Version | Flags | Checks 1 to 4 | Check 5 | Comparisons made | Per 1,000 | 95% range |
|---|---|---|---|---|---|---|
| checks-v1 | 324 | 38 | 286 | 19332 | 16.8 | 11.0 to 22.9 |
| checks-v2 | 95 | 15 | 80 | 19413 | 4.9 | 3.0 to 6.8 |
| checks-v3 | 108 | 14 | 94 | 19412 | 5.6 | 3.0 to 8.5 |

### Unchanged filings by check

| Version | Check | Pass | Explained | Explained: Math only, no note found | Needs review | Couldn't check | Filing couldn't be read |
|---|---|---|---|---|---|---|---|
| checks-v1 | 1 | 106 | 0 | 0 | 0 | 2 | 0 |
| checks-v1 | 2 | 94 | 0 | 0 | 14 | 0 | 0 |
| checks-v1 | 3 | 104 | 0 | 0 | 0 | 4 | 0 |
| checks-v1 | 4 | 99 | 0 | 0 | 5 | 4 | 0 |
| checks-v1 | 5 | 42 | 23 | 7 | 36 | 0 | 0 |
| checks-v2 | 1 | 106 | 0 | 0 | 0 | 2 | 0 |
| checks-v2 | 2 | 100 | 0 | 0 | 8 | 0 | 0 |
| checks-v2 | 3 | 105 | 0 | 0 | 0 | 3 | 0 |
| checks-v2 | 4 | 104 | 0 | 0 | 2 | 2 | 0 |
| checks-v2 | 5 | 43 | 34 | 8 | 23 | 0 | 0 |
| checks-v3 | 1 | 106 | 0 | 0 | 0 | 2 | 0 |
| checks-v3 | 2 | 101 | 0 | 0 | 7 | 0 | 0 |
| checks-v3 | 3 | 105 | 0 | 0 | 0 | 3 | 0 |
| checks-v3 | 4 | 104 | 0 | 0 | 2 | 2 | 0 |
| checks-v3 | 5 | 44 | 34 | 8 | 22 | 0 | 0 |

### False alarms after judging

This sample does not represent the average public company. It takes equal numbers from each industry and size, so every result describes these filings only.

|  | checks-v1 | checks-v2 | checks-v3 |
|---|---|---|---|
| Flagged filings | 44 of 108 | 30 of 108 | 28 of 108 |
| Individual flags | 324 | 95 | 108 |
| False alarms by filing | 37 of 108 (34.3%) | 24 of 108 (22.2%) | 22 of 108 (20.4%) |
| Wrong individual flags | 299 of 324 (92.3%) | 88 of 95 (92.6%) | 100 of 108 (92.6%) |
|   95% range, by filing | 26.9% to 41.7% | 16.7% to 27.8% | 14.8% to 25.9% |
|   95% range, individual flags | 82.4% to 98.8% | 86.3% to 97% | 83.6% to 97.4% |
| Filings with numbers that contradict each other | 0 | 1 | 1 |
| Filings with only changed numbers and no note found | 7 | 5 | 5 |
| Filings with at least one wrong flag | 44 | 28 | 25 |
| Real flags: contradict each other | 0 | 1 | 2 |
| Real flags: changed with no note found | 25 | 6 | 6 |
| Wrong flags: can't tell | 4 | 4 | 3 |
| Wrong flags: without a label | 0 | 0 | 0 |
| Wrong flags per 1,000 comparisons | 15.5 | 4.5 | 5.2 |
|   95% range | 10.0 to 21.3 | 2.7 to 6.4 | 2.6 to 8.1 |

- Numbers that contradict each other are the stronger evidence. A changed number with no note found may have a good reason that isn't stated.
- Every flag was judged twice, the second time without seeing the first label. The two disagreed on 2 of 339 flags (0.6%): 1 can't tell then our mistake, 1 our mistake then real. Those count as can't tell. 2 more were can't tell from the start, because a number wasn't found on a page. The project owner changed 0 of 341 labels. All labels are in heldout-flag-labels.csv.

### checks-v3: planted errors caught, all lines

This sample does not represent the average public company. It takes equal numbers from each industry and size, so every result describes these filings only.

| Kind | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| 0.5% | 240 of 279 | 86% | 82.1% to 89.7% | 34 | 0 | 5 | 0 | 43 |
| 1% | 252 of 289 | 87.2% | 83.9% to 90.4% | 32 | 0 | 5 | 0 | 33 |
| 5% | 267 of 305 | 87.5% | 84.1% to 90.7% | 32 | 0 | 6 | 0 | 17 |
| 20% | 287 of 310 | 92.6% | 89.8% to 95.1% | 17 | 0 | 6 | 0 | 12 |
| swapped digits | 278 of 293 | 94.9% | 92.5% to 97% | 9 | 0 | 6 | 0 | 29 |
| wrong sign | 296 of 310 | 95.5% | 93.3% to 97.4% | 8 | 0 | 6 | 0 | 12 |
| wrong year | 283 of 301 | 94% | 91.6% to 96.3% | 12 | 0 | 6 | 0 | 21 |
| All 7 kinds | 1903 of 2087 | 91.2% | 88.8% to 93.4% | 144 | 0 | 40 | 0 | 167 |
| Prior year 5% (check 5), apart | 93 of 100 | 93% | 88.6% to 97% | 5 | 2 (0 by math only) | 2 | 0 | 8 |

### checks-v3: planted errors caught, lines the checks are meant to cover

This sample does not represent the average public company. It takes equal numbers from each industry and size, so every result describes these filings only.

| Kind | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| 0.5% | 239 of 271 | 88.2% | 84.3% to 91.7% | 27 | 0 | 5 | 0 | 43 |
| 1% | 251 of 281 | 89.3% | 86.2% to 92.4% | 25 | 0 | 5 | 0 | 33 |
| 5% | 266 of 297 | 89.6% | 86.3% to 92.6% | 25 | 0 | 6 | 0 | 17 |
| 20% | 286 of 302 | 94.7% | 92.2% to 97% | 10 | 0 | 6 | 0 | 12 |
| swapped digits | 277 of 285 | 97.2% | 95.2% to 98.9% | 2 | 0 | 6 | 0 | 29 |
| wrong sign | 295 of 302 | 97.7% | 95.8% to 99% | 1 | 0 | 6 | 0 | 12 |
| wrong year | 282 of 294 | 95.9% | 93.7% to 97.9% | 6 | 0 | 6 | 0 | 20 |
| All 7 kinds | 1896 of 2032 | 93.3% | 91.2% to 95.1% | 96 | 0 | 40 | 0 | 166 |
| Prior year 5% (check 5), apart | 86 of 90 | 95.6% | 91.9% to 98.9% | 4 | 2 (0 by math only) | 0 | 0 | 7 |

### checks-v3: planted errors by the size of the change

The 7 kinds together, by how far the wrong number is from the right one.

| Size and lines | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place |
|---|---|---|---|---|---|---|---|
| under 0.75%, all lines | 310 of 353 | 87.8% | 83.9% to 91.4% | 37 | 0 | 6 | 0 |
| 0.75% to 3%, all lines | 307 of 348 | 88.2% | 85% to 91.3% | 35 | 0 | 6 | 0 |
| 3% to 10%, all lines | 357 of 404 | 88.4% | 85.2% to 91.4% | 39 | 0 | 8 | 0 |
| 10% to 50%, all lines | 446 of 480 | 92.9% | 90.2% to 95.4% | 22 | 0 | 12 | 0 |
| 50% or more, all lines | 475 of 494 | 96.2% | 94% to 98% | 11 | 0 | 8 | 0 |
| was zero, all lines | 8 of 8 | 100% | 59% to 100% | 0 | 0 | 0 | 0 |
| under 0.75%, lines the checks are meant to cover | 309 of 344 | 89.8% | 86.1% to 93.2% | 29 | 0 | 6 | 0 |
| 0.75% to 3%, lines the checks are meant to cover | 306 of 338 | 90.5% | 87.6% to 93.4% | 26 | 0 | 6 | 0 |
| 3% to 10%, lines the checks are meant to cover | 355 of 390 | 91% | 88.1% to 93.7% | 27 | 0 | 8 | 0 |
| 10% to 50%, lines the checks are meant to cover | 445 of 469 | 94.9% | 92.4% to 97.1% | 12 | 0 | 12 | 0 |
| 50% or more, lines the checks are meant to cover | 473 of 483 | 97.9% | 96% to 99.4% | 2 | 0 | 8 | 0 |
| was zero, lines the checks are meant to cover | 8 of 8 | 100% | 59% to 100% | 0 | 0 | 0 | 0 |

### The three versions of my checks: planted errors caught, all lines

| Version | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| checks-v1 | 1876 of 2087 | 89.9% | 87.6% to 92.1% | 176 | 0 | 35 | 0 | 167 |
| prior year 5%, checks-v1 | 95 of 100 | 95% | 91.2% to 98.1% | 3 | 0 | 2 | 0 | 8 |
| checks-v2 | 1903 of 2087 | 91.2% | 88.8% to 93.4% | 144 | 0 | 40 | 0 | 167 |
| prior year 5%, checks-v2 | 93 of 100 | 93% | 88.6% to 97% | 5 | 2 (0 by math only) | 2 | 0 | 8 |
| checks-v3 | 1903 of 2087 | 91.2% | 88.8% to 93.4% | 144 | 0 | 40 | 0 | 167 |
| prior year 5%, checks-v3 | 93 of 100 | 93% | 88.6% to 97% | 5 | 2 (0 by math only) | 2 | 0 | 8 |

### The three versions of my checks: planted errors caught, lines the checks are meant to cover

| Version | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| checks-v1 | 1869 of 2032 | 92% | 90% to 93.8% | 128 | 0 | 35 | 0 | 166 |
| prior year 5%, checks-v1 | 88 of 90 | 97.8% | 95.3% to 100% | 2 | 0 | 0 | 0 | 7 |
| checks-v2 | 1896 of 2032 | 93.3% | 91.2% to 95.1% | 96 | 0 | 40 | 0 | 166 |
| prior year 5%, checks-v2 | 86 of 90 | 95.6% | 91.9% to 98.9% | 4 | 2 (0 by math only) | 0 | 0 | 7 |
| checks-v3 | 1896 of 2032 | 93.3% | 91.2% to 95.1% | 96 | 0 | 40 | 0 | 166 |
| prior year 5%, checks-v3 | 86 of 90 | 95.6% | 91.9% to 98.9% | 4 | 2 (0 by math only) | 0 | 0 | 7 |

### Differences between versions, in percentage points

| Versions | Measure | Out of | Difference | 95% range |
|---|---|---|---|---|
| checks-v3 minus checks-v2 | errors caught, all lines | 2087 | 0 | the same in every filing (up to 3.4% of companies could differ) |
| checks-v3 minus checks-v2 | errors caught, lines the checks are meant to cover | 2032 | 0 | the same in every filing (up to 3.4% of companies could differ) |
| checks-v3 minus checks-v2 | unchanged filings flagged | 108 | -1.9 | -3.7 to 0 |
| checks-v3 minus checks-v1 | errors caught, all lines | 2087 | +1.3 | +0.4 to +2.3 |
| checks-v3 minus checks-v1 | errors caught, lines the checks are meant to cover | 2032 | +1.3 | +0.4 to +2.3 |
| checks-v3 minus checks-v1 | unchanged filings flagged | 108 | -14.8 | -20.4 to -9.3 |
| checks-v3 minus DQC, number rules | errors caught, all lines | 708 | +5.4 | +1.4 to +9.6 |
| checks-v3 minus DQC, number rules | errors caught, lines the checks are meant to cover | 687 | +5.8 | +1.7 to +10.1 |
| checks-v3 minus DQC, number rules | unchanged filings flagged | 108 | -13.9 | -22.2 to -6.5 |
| Combined, number rules minus checks-v3 | errors caught, all lines | 708 | +2.5 | +1.1 to +4.2 |
| Combined, number rules minus checks-v3 | errors caught, lines the checks are meant to cover | 687 | +2.3 | +0.9 to +4 |
| Combined, number rules minus checks-v3 | unchanged filings flagged | 108 | +24.1 | +17.6 to +30.6 |

### DQC, number rules: planted errors caught, all lines

The copies with a planted error ran only the number-comparing rules.

| Kind | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| 0.5% | 74 of 96 | 77.1% | 69.9% to 83.8% | 22 | 0 | 0 | 0 | 12 |
| 1% | 78 of 98 | 79.6% | 73% to 85.7% | 20 | 0 | 0 | 0 | 10 |
| 5% | 86 of 103 | 83.5% | 77.4% to 89.3% | 17 | 0 | 0 | 0 | 5 |
| 20% | 89 of 105 | 84.8% | 78.8% to 90.5% | 16 | 0 | 0 | 0 | 3 |
| swapped digits | 87 of 99 | 87.9% | 82.4% to 93% | 12 | 0 | 0 | 0 | 9 |
| wrong sign | 102 of 105 | 97.1% | 94.3% to 100% | 3 | 0 | 0 | 0 | 3 |
| wrong year | 90 of 102 | 88.2% | 83% to 93.1% | 12 | 0 | 0 | 0 | 6 |
| All 7 kinds | 606 of 708 | 85.6% | 80.8% to 90% | 102 | 0 | 0 | 0 | 48 |

### DQC, number rules: planted errors caught, lines the checks are meant to cover

The copies with a planted error ran only the number-comparing rules.

| Kind | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| 0.5% | 74 of 93 | 79.6% | 72.7% to 86% | 19 | 0 | 0 | 0 | 12 |
| 1% | 78 of 95 | 82.1% | 76% to 87.8% | 17 | 0 | 0 | 0 | 10 |
| 5% | 86 of 100 | 86% | 80.2% to 91.2% | 14 | 0 | 0 | 0 | 5 |
| 20% | 89 of 102 | 87.3% | 81.6% to 92.3% | 13 | 0 | 0 | 0 | 3 |
| swapped digits | 87 of 96 | 90.6% | 85.9% to 94.9% | 9 | 0 | 0 | 0 | 9 |
| wrong sign | 100 of 102 | 98% | 96% to 100% | 2 | 0 | 0 | 0 | 3 |
| wrong year | 90 of 99 | 90.9% | 86.1% to 95.1% | 9 | 0 | 0 | 0 | 6 |
| All 7 kinds | 604 of 687 | 87.9% | 83.7% to 91.8% | 83 | 0 | 0 | 0 | 48 |

### Combined, number rules: planted errors caught, all lines

| Kind | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| 0.5% | 84 of 96 | 87.5% | 81.5% to 92.9% | 12 | 0 | 0 | 0 | 12 |
| 1% | 89 of 98 | 90.8% | 86.1% to 95% | 9 | 0 | 0 | 0 | 10 |
| 5% | 95 of 103 | 92.2% | 87.5% to 96.2% | 8 | 0 | 0 | 0 | 5 |
| 20% | 98 of 105 | 93.3% | 89.3% to 97.1% | 7 | 0 | 0 | 0 | 3 |
| swapped digits | 95 of 99 | 96% | 92.6% to 99% | 4 | 0 | 0 | 0 | 9 |
| wrong sign | 104 of 105 | 99% | 97.2% to 100% | 1 | 0 | 0 | 0 | 3 |
| wrong year | 97 of 102 | 95.1% | 91.3% to 98.1% | 5 | 0 | 0 | 0 | 6 |
| All 7 kinds | 662 of 708 | 93.5% | 90.2% to 96.4% | 46 | 0 | 0 | 0 | 48 |

### Combined, number rules: planted errors caught, lines the checks are meant to cover

| Kind | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| 0.5% | 84 of 93 | 90.3% | 84.9% to 95.3% | 9 | 0 | 0 | 0 | 12 |
| 1% | 89 of 95 | 93.7% | 89.9% to 96.9% | 6 | 0 | 0 | 0 | 10 |
| 5% | 95 of 100 | 95% | 91.2% to 98% | 5 | 0 | 0 | 0 | 5 |
| 20% | 98 of 102 | 96.1% | 93% to 99% | 4 | 0 | 0 | 0 | 3 |
| swapped digits | 95 of 96 | 99% | 96.9% to 100% | 1 | 0 | 0 | 0 | 9 |
| wrong sign | 102 of 102 | 100% | 96.4% to 100% | 0 | 0 | 0 | 0 | 3 |
| wrong year | 97 of 99 | 98% | 95.8% to 100% | 2 | 0 | 0 | 0 | 6 |
| All 7 kinds | 660 of 687 | 96.1% | 94% to 97.9% | 27 | 0 | 0 | 0 | 48 |

- DQC, counted the way phase3.dqc_score does: 613 caught. 7 of them only repeat a finding the unchanged filing already has, and 0 more count here because the message uses the line's full name in place of its tag.
- DQC's score carries some luck that the ranges don't show. Its rule 0118 finds different things depending on Python's internal ordering and the folder's name. On 54 tuning copies two equally fair ways of running it caught 39 and 35. This run used one fixed way.

### AI only: planted errors caught, all lines

| Kind | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| 0.5% | 2 of 8 | 25% | 0% to 60% | 4 | 0 | 2 | 4 | 0 |
| 1% | 1 of 8 | 12.5% | 0% to 40% | 7 | 0 | 0 | 5 | 0 |
| 5% | 2 of 8 | 25% | 0% to 60% | 6 | 0 | 0 | 6 | 0 |
| 20% | 3 of 7 | 42.9% | 0% to 83.3% | 3 | 0 | 1 | 2 | 0 |
| swapped digits | 2 of 7 | 28.6% | 0% to 66.7% | 5 | 0 | 0 | 3 | 0 |
| wrong sign | 2 of 8 | 25% | 0% to 60% | 5 | 0 | 1 | 4 | 0 |
| wrong year | 1 of 9 | 11.1% | 0% to 37.5% | 6 | 0 | 2 | 6 | 0 |
| All 7 kinds | 13 of 55 | 23.6% | 10.7% to 38.2% | 36 | 0 | 6 | 30 | 0 |

### AI only: planted errors caught, lines the checks are meant to cover

| Kind | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| 0.5% | 2 of 7 | 28.6% | 0% to 66.7% | 3 | 0 | 2 | 3 | 0 |
| 1% | 1 of 7 | 14.3% | 0% to 50% | 6 | 0 | 0 | 4 | 0 |
| 5% | 2 of 8 | 25% | 0% to 60% | 6 | 0 | 0 | 6 | 0 |
| 20% | 3 of 7 | 42.9% | 0% to 83.3% | 3 | 0 | 1 | 2 | 0 |
| swapped digits | 2 of 7 | 28.6% | 0% to 66.7% | 5 | 0 | 0 | 3 | 0 |
| wrong sign | 2 of 8 | 25% | 0% to 60% | 5 | 0 | 1 | 4 | 0 |
| wrong year | 1 of 9 | 11.1% | 0% to 37.5% | 6 | 0 | 2 | 6 | 0 |
| All 7 kinds | 13 of 53 | 24.5% | 10.9% to 39.6% | 34 | 0 | 6 | 28 | 0 |

### Four-way comparison: unchanged filings flagged, before any judging

This sample does not represent the average public company. It takes equal numbers from each industry and size, so every result describes these filings only.

28 filings and 55 planted errors that all four versions ran. Out of the AI's 28 filings and 55 errors.

28 of these companies are the only one from their group, so those were resampled together, not within groups.

| Version | Filings flagged | Share | 95% range | No answer | Couldn't run |
|---|---|---|---|---|---|
| checks-v3 | 7 of 28 | 25% | 10.7% to 42.9% | 0 | 0 |
| DQC, number rules | 11 of 28 | 39.3% | 21.4% to 57.1% | 0 | 0 |
| DQC, all rules | 26 of 28 | 92.9% | 82.1% to 100% | 0 | 0 |
| AI only | 22 of 28 | 78.6% | 60.7% to 92.9% | 2 | 0 |
| Combined, number rules | 15 of 28 | 53.6% | 35.7% to 71.4% | 0 | 0 |
| Combined, all rules | 26 of 28 | 92.9% | 82.1% to 100% | 0 | 0 |

- Only my checks' flags are judged one by one, so this comparison uses the count before judging for every version.

### Four-way comparison: planted errors caught, all lines

This sample does not represent the average public company. It takes equal numbers from each industry and size, so every result describes these filings only.

| Version | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| checks-v3 | 53 of 55 | 96.4% | 88.9% to 100% | 2 | 0 | 0 | 0 | 0 |
| DQC, number rules | 46 of 55 | 83.6% | 70.9% to 94.5% | 9 | 0 | 0 | 0 | 0 |
| AI only | 13 of 55 | 23.6% | 10.7% to 38.2% | 36 | 0 | 6 | 30 | 0 |
| Combined, number rules | 53 of 55 | 96.4% | 88.9% to 100% | 2 | 0 | 0 | 0 | 0 |

### Four-way comparison: planted errors caught, lines the checks are meant to cover

This sample does not represent the average public company. It takes equal numbers from each industry and size, so every result describes these filings only.

| Version | Caught | Share | 95% range | Missed | Of these, wrongly Explained | Couldn't check | Flagged in the wrong place | Nothing planted |
|---|---|---|---|---|---|---|---|---|
| checks-v3 | 53 of 53 | 100% | 87.2% to 100% | 0 | 0 | 0 | 0 | 0 |
| DQC, number rules | 46 of 53 | 86.8% | 75% to 96.4% | 7 | 0 | 0 | 0 | 0 |
| AI only | 13 of 53 | 24.5% | 10.9% to 39.6% | 34 | 0 | 6 | 28 | 0 |
| Combined, number rules | 53 of 53 | 100% | 87.2% to 100% | 0 | 0 | 0 | 0 | 0 |

- The all-lines rate is the fair one between versions, because the covered lines are the ones my checks cover.

### Four-way comparison: errors caught by kind, all lines, counts only

| Kind | checks-v3 | DQC, number rules | AI only | Combined, number rules |
|---|---|---|---|---|
| 0.5% | 7 of 8 | 5 of 8 | 2 of 8 | 7 of 8 |
| 1% | 7 of 8 | 5 of 8 | 1 of 8 | 7 of 8 |
| 5% | 8 of 8 | 8 of 8 | 2 of 8 | 8 of 8 |
| 20% | 7 of 7 | 7 of 7 | 3 of 7 | 7 of 7 |
| swapped digits | 7 of 7 | 7 of 7 | 2 of 7 | 7 of 7 |
| wrong sign | 8 of 8 | 7 of 8 | 2 of 8 | 8 of 8 |
| wrong year | 9 of 9 | 7 of 9 | 1 of 9 | 9 of 9 |

### Four-way comparison: differences, in percentage points

| Versions | Measure | Out of | Difference | 95% range |
|---|---|---|---|---|
| checks-v3 minus DQC, number rules | errors caught, all lines | 55 | +12.7 | +3.6 to +24.5 |
| checks-v3 minus DQC, number rules | errors caught, lines the checks are meant to cover | 53 | +13.2 | +3.6 to +25 |
| checks-v3 minus DQC, number rules | unchanged filings flagged | 28 | -14.3 | -39.3 to +10.7 |
| checks-v3 minus AI only | errors caught, all lines | 55 | +72.7 | +57.1 to +87.3 |
| checks-v3 minus AI only | errors caught, lines the checks are meant to cover | 53 | +75.5 | +60.4 to +89.1 |
| checks-v3 minus AI only | unchanged filings flagged | 28 | -53.6 | -78.6 to -28.6 |
| DQC, number rules minus AI only | errors caught, all lines | 55 | +60 | +39.6 to +78.6 |
| DQC, number rules minus AI only | errors caught, lines the checks are meant to cover | 53 | +62.3 | +41.5 to +80.8 |
| DQC, number rules minus AI only | unchanged filings flagged | 28 | -39.3 | -60.7 to -14.3 |
| Combined, number rules minus checks-v3 | errors caught, all lines | 55 | 0 | the same in every filing (up to 12.3% of companies could differ) |
| Combined, number rules minus checks-v3 | errors caught, lines the checks are meant to cover | 53 | 0 | the same in every filing (up to 12.8% of companies could differ) |
| Combined, number rules minus checks-v3 | unchanged filings flagged | 28 | +28.6 | +14.3 to +46.4 |
| Combined, number rules minus DQC, number rules | errors caught, all lines | 55 | +12.7 | +3.6 to +24.5 |
| Combined, number rules minus DQC, number rules | errors caught, lines the checks are meant to cover | 53 | +13.2 | +3.6 to +25 |
| Combined, number rules minus DQC, number rules | unchanged filings flagged | 28 | +14.3 | +3.6 to +28.6 |

### Real corrected filings (never added to planted errors)

| Group | Filings | checks-v1 flagged | checks-v2 flagged | checks-v3 flagged | DQC number rules flagged | Combined flagged | Checks couldn't read | DQC couldn't run |
|---|---|---|---|---|---|---|---|---|
| not a correction | 4 | 3 | 2 | 1 | 1 | 2 | 0 | 0 |
| real correction, outside what the checks test | 25 | 14 | 10 | 10 | 5 | 13 | 1 | 0 |
| real correction, within what the checks test | 4 | 3 | 3 | 3 | 4 | 4 | 1 | 0 |
| unclear | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 |
| changed only before the notice, any label | 6 | 4 | 2 | 2 | 2 | 3 | 0 | 0 |

- checks-v1 caught 3 of the 4 real corrections within what the checks test (75%, exact 95% range 19.4% to 99.4%).
- checks-v2 caught 2 of the 4 real corrections within what the checks test (50%, exact 95% range 6.8% to 93.2%).
- checks-v3 caught 2 of the 4 real corrections within what the checks test (50%, exact 95% range 6.8% to 93.2%).
- Read each of these flags against the reason in the next table: a flag about something else isn't a catch.
- A flag from check 5 compares with last year's filing. It isn't a catch of the original error.
- A flag on an "outside" filing isn't a catch either.

### Corrected filings flagged by checks-v3

| Company | Group | Checks | Why it is in this group |
|---|---|---|---|
| Zeo Energy Corp. | not a correction | 4 | Not counted: not a correction |
| Nutex Health Inc. | real correction, outside what the checks test | 2 and 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| Birchtech Corp. | real correction, outside what the checks test | 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| CENTURY ALUMINUM CO | real correction, outside what the checks test | 2 and 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| Eledon Pharmaceuticals, Inc. | real correction, outside what the checks test | 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| SANUWAVE Health, Inc. | real correction, outside what the checks test | 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| Crypto Co | real correction, outside what the checks test | 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| MOVADO GROUP INC | real correction, outside what the checks test | 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| Moatable, Inc. | real correction, outside what the checks test | 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| DSS, INC. | real correction, outside what the checks test | 2 and 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| Arhaus, Inc. | real correction, outside what the checks test | 4 and 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| TOKEN COMMUNITIES LTD. | real correction, within what the checks test | 2 and 4 and 5 | cashflow: Effect of exchange rate changes on cash and equivalents (2022-06-30): the corrections differ by 312 |
| GlobalTech Corp | real correction, within what the checks test | 2 and 5 | cashflow: Net cash (used in)/generated from operating activities (2024-12-31): the corrections differ by 2,259,685 |
| Compass Diversified Holdings | real correction, within what the checks test | 5 | cashflow: Net cash provided by (used in) operating activities - continuing operations (2023-12-31): the corrections differ by 6,346,000 |
| NOCERA, INC. | unclear | 2 and 5 | Not counted: unclear |
| U S GLOBAL INVESTORS INC | changed only before the notice, any label | 5 | The corrections to totals and their parts match, so the wrong numbers added up |
| Globaltek Ventures, Inc. | changed only before the notice, any label | 4 | income: Net income (loss) (2024-12-31): the corrections differ by -400 |

### checks-v3 by industry, counts only

| Industry | Filings | Flagged | False alarms by filing | Wrong individual flags | Planted errors caught | Couldn't check | Prior year 5% caught |
|---|---|---|---|---|---|---|---|
| Banks and other finance | 9 | 3 | 1 | 5 of 7 | 162 of 170 | 0 | 8 of 8 |
| Construction and real estate | 9 | 3 | 2 | 6 of 9 | 147 of 183 | 26 | 8 of 8 |
| Energy and mining | 9 | 0 | 0 | 0 of 0 | 162 of 177 | 0 | 7 of 8 |
| Food and consumer goods | 9 | 3 | 3 | 37 of 37 | 161 of 170 | 0 | 8 of 9 |
| Health | 9 | 0 | 0 | 0 of 0 | 168 of 182 | 0 | 9 of 9 |
| Industrial | 9 | 1 | 1 | 2 of 2 | 161 of 177 | 0 | 8 of 9 |
| Insurance | 9 | 2 | 2 | 11 of 11 | 152 of 185 | 14 | 6 of 7 |
| Other services and farming | 9 | 1 | 1 | 2 of 2 | 155 of 167 | 0 | 8 of 9 |
| Retail and wholesale | 9 | 2 | 1 | 1 of 2 | 165 of 182 | 0 | 7 of 8 |
| Technology | 9 | 4 | 2 | 17 of 19 | 155 of 157 | 0 | 7 of 8 |
| Transport and communications | 9 | 3 | 3 | 3 of 3 | 152 of 163 | 0 | 9 of 9 |
| Utilities | 9 | 6 | 6 | 16 of 16 | 163 of 174 | 0 | 8 of 8 |

### checks-v3 by size, counts only

| Size | Filings | Flagged | False alarms by filing | Wrong individual flags | Planted errors caught | Couldn't check | Prior year 5% caught |
|---|---|---|---|---|---|---|---|
| Accelerated | 39 | 4 | 4 | 16 of 16 | 716 of 767 | 7 | 32 of 34 |
| Large | 36 | 9 | 8 | 21 of 22 | 608 of 699 | 33 | 31 of 35 |
| Small | 33 | 15 | 10 | 63 of 70 | 579 of 621 | 0 | 30 of 31 |
