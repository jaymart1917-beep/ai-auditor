## Fair test of checks-v4

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

> **This sample does not represent the average public company. It takes equal numbers from each industry and size, so every result describes these filings only.**

### What this is

180 filings with no known corrections, checked by checks-v4 (main version) and checks-v3. Each share has its 95% range by company.

Every flag was judged twice, the second time without seeing the first label. The two disagreed on 4 of 484 flags (0.8%): 2 can't tell then our mistake, 1 our mistake then real, 1 real then our mistake. Those count as can't tell. 0 more were can't tell from the start, because a number wasn't found on a page.

The project owner's own check of the labels: not done, the owner chose to go on without it.

Fingerprint of the results: 8081091102e97e94db993419557d4a275e9598fe4b509da0e1a31ee99dbbd0ca

### Is checks-v4 better?

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

Yes: v4's false alarms by filing are lower than v3's.

No: the 95% range of that difference doesn't include zero.

Yes: v4 catches at most 1 percentage point fewer planted errors, in this year's and in last year's numbers.

checks-v4 was NOT shown to be better than checks-v3.

### All five checks

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

|  | checks-v4 | checks-v3 |
|---|---|---|
| Filings flagged | 56 of 180 | 60 of 180 |
| False alarms by filing | 45 of 180 (25%), 19.4% to 30.6% | 49 of 180 (27.2%), 21.7% to 32.8% |
| Wrong individual flags | 411 of 437 (94.1%), 86.5% to 97.8% | 419 of 445 (94.2%), 87.1% to 97.8% |
| Owner's own check of the labels | not done, the owner chose to go on without it | not done, the owner chose to go on without it |
| Real flags: numbers contradict each other | 4 | 4 |
| Real flags: changed with no note found | 22 | 22 |
| Wrong flags: can't tell or no label | 4 | 4 |
| Errors planted in this year's numbers caught, all lines | 3119 of 3385 (92.1%), 90.2% to 93.9% | 3119 of 3385 (92.1%), 90.2% to 93.9% |
|   only lines these checks are meant to cover | 3112 of 3294 (94.5%), 93% to 95.9% | 3112 of 3294 (94.5%), 93% to 95.9% |
| Errors planted in last year's numbers caught, one per filing | 161 of 165 (97.6%), 95.6% to 99.4% | 161 of 165 (97.6%), 95.6% to 99.4% |
| Errors planted in last year's numbers caught, extra ones | 1958 of 2048 (95.6%), 94.7% to 96.5% | 1953 of 2048 (95.4%), 94.4% to 96.3% |
| Planted errors wrongly explained | 12 | 14 |
| Planted errors that couldn't be checked | 53 | 53 |
| Planted errors that crashed the checks (counted as missed) | 0 | 3 |
| Filings that couldn't be read | 0 | 0 |

### Checks 1 to 4

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

|  | checks-v4 | checks-v3 |
|---|---|---|
| Filings flagged | 25 of 180 | 25 of 180 |
| False alarms by filing | 22 of 180 (12.2%), 8.3% to 16.7% | 22 of 180 (12.2%), 8.3% to 16.7% |
| Wrong individual flags | 64 of 68 (94.1%), 84.3% to 100% | 64 of 68 (94.1%), 84.3% to 100% |
| Owner's own check of the labels | not done, the owner chose to go on without it | not done, the owner chose to go on without it |
| Real flags: numbers contradict each other | 4 | 4 |
| Wrong flags: can't tell or no label | 0 | 0 |
| Errors planted in this year's numbers caught, all lines | 3119 of 3385 (92.1%), 90.2% to 93.9% | 3119 of 3385 (92.1%), 90.2% to 93.9% |
|   only lines these checks are meant to cover | 3112 of 3294 (94.5%), 93% to 95.9% | 3112 of 3294 (94.5%), 93% to 95.9% |
| Errors planted in last year's numbers caught, one per filing | 145 of 165 (87.9%), 83.5% to 92% | 145 of 165 (87.9%), 83.5% to 92% |
| Errors planted in last year's numbers caught, extra ones | 1822 of 2048 (89%), 87.2% to 90.6% | 1822 of 2048 (89%), 87.2% to 90.6% |
| Planted errors wrongly explained | 0 | 0 |
| Planted errors that couldn't be checked | 54 | 54 |
| Planted errors that crashed the checks (counted as missed) | 0 | 3 |
| Filings that couldn't be read | 0 | 0 |

- The rules count only check 5 as meant to find errors in last year's numbers. Checks 1 to 4 also find many, because they add up that column too.

### Check 5

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

|  | checks-v4 | checks-v3 |
|---|---|---|
| Filings flagged | 39 of 180 | 44 of 180 |
| False alarms by filing | 31 of 180 (17.2%), 12.8% to 22.2% | 36 of 180 (20%), 15% to 25.6% |
| Wrong individual flags | 347 of 369 (94%), 84.1% to 98.2% | 355 of 377 (94.2%), 85.3% to 98.2% |
| Owner's own check of the labels | not done, the owner chose to go on without it | not done, the owner chose to go on without it |
| Real flags: changed with no note found | 22 | 22 |
| Wrong flags: can't tell or no label | 4 | 4 |
| Errors planted in this year's numbers caught, all lines | 6 of 3385 (0.2%), 0% to 0.5% | 6 of 3385 (0.2%), 0% to 0.5% |
| Errors planted in last year's numbers caught, one per filing | 150 of 165 (90.9%), 86.8% to 94.6% | 149 of 165 (90.3%), 86.1% to 94.2% |
| Errors planted in last year's numbers caught, extra ones | 1627 of 2048 (79.4%), 77.5% to 81.2% | 1616 of 2048 (78.9%), 77.1% to 80.6% |
| Planted errors wrongly explained | 17 | 28 |
| Planted errors that couldn't be checked | 6 | 6 |
| Planted errors that crashed the checks (counted as missed) | 0 | 3 |
| Filings that couldn't be read | 0 | 0 |

### checks-v4 minus checks-v3, in percentage points

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

| Checks | Measure | Out of | Difference | 95% range |
|---|---|---|---|---|
| all five checks | false alarms by filing | 180 | -2.2 | -5 to +0.6 |
| all five checks | errors planted in this year's numbers caught | 3385 | 0 | the same in every filing (up to 2.1% of companies could differ) |
| all five checks | errors planted in last year's numbers caught | 2213 | +0.2 | +0 to +0.4 |
| checks 1 to 4 | false alarms by filing | 180 | 0 | the same in every filing (up to 2% of companies could differ) |
| checks 1 to 4 | errors planted in this year's numbers caught | 3385 | 0 | the same in every filing (up to 2.1% of companies could differ) |
| checks 1 to 4 | errors planted in last year's numbers caught | 2213 | 0 | the same in every filing (up to 2.1% of companies could differ) |
| check 5 | false alarms by filing | 180 | -2.8 | -5.6 to 0 |
| check 5 | errors planted in this year's numbers caught | 3385 | 0 | the same in every filing (up to 2.1% of companies could differ) |
| check 5 | errors planted in last year's numbers caught | 2213 | +0.5 | -0.1 to +1.1 |

### All five checks, without EchoStar

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

|  | checks-v4 | checks-v3 |
|---|---|---|
| Filings flagged | 55 of 179 | 59 of 179 |
| False alarms by filing | 44 of 179 (24.6%), 19.6% to 30.2% | 48 of 179 (26.8%), 21.2% to 32.4% |
| Wrong individual flags | 317 of 343 (92.4%), 83.8% to 97.1% | 325 of 351 (92.6%), 84.8% to 97.1% |
| Owner's own check of the labels | not done, the owner chose to go on without it | not done, the owner chose to go on without it |
| Real flags: numbers contradict each other | 4 | 4 |
| Real flags: changed with no note found | 22 | 22 |
| Wrong flags: can't tell or no label | 4 | 4 |
| Errors planted in this year's numbers caught, all lines | 3098 of 3364 (92.1%), 90.1% to 93.9% | 3098 of 3364 (92.1%), 90.1% to 93.9% |
|   only lines these checks are meant to cover | 3091 of 3273 (94.4%), 92.9% to 95.9% | 3091 of 3273 (94.4%), 92.9% to 95.9% |
| Errors planted in last year's numbers caught, one per filing | 160 of 164 (97.6%), 95.6% to 99.4% | 160 of 164 (97.6%), 95.6% to 99.4% |
| Errors planted in last year's numbers caught, extra ones | 1946 of 2036 (95.6%), 94.6% to 96.5% | 1941 of 2036 (95.3%), 94.3% to 96.3% |
| Planted errors wrongly explained | 12 | 14 |
| Planted errors that couldn't be checked | 53 | 53 |
| Planted errors that crashed the checks (counted as missed) | 0 | 3 |
| Filings that couldn't be read | 0 | 0 |

### Checks 1 to 4, without EchoStar

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

|  | checks-v4 | checks-v3 |
|---|---|---|
| Filings flagged | 25 of 179 | 25 of 179 |
| False alarms by filing | 22 of 179 (12.3%), 8.4% to 16.8% | 22 of 179 (12.3%), 8.4% to 16.8% |
| Wrong individual flags | 64 of 68 (94.1%), 84% to 100% | 64 of 68 (94.1%), 84% to 100% |
| Owner's own check of the labels | not done, the owner chose to go on without it | not done, the owner chose to go on without it |
| Real flags: numbers contradict each other | 4 | 4 |
| Wrong flags: can't tell or no label | 0 | 0 |
| Errors planted in this year's numbers caught, all lines | 3098 of 3364 (92.1%), 90.1% to 93.9% | 3098 of 3364 (92.1%), 90.1% to 93.9% |
|   only lines these checks are meant to cover | 3091 of 3273 (94.4%), 92.9% to 95.9% | 3091 of 3273 (94.4%), 92.9% to 95.9% |
| Errors planted in last year's numbers caught, one per filing | 144 of 164 (87.8%), 83.4% to 92% | 144 of 164 (87.8%), 83.4% to 92% |
| Errors planted in last year's numbers caught, extra ones | 1810 of 2036 (88.9%), 87.1% to 90.6% | 1810 of 2036 (88.9%), 87.1% to 90.6% |
| Planted errors wrongly explained | 0 | 0 |
| Planted errors that couldn't be checked | 54 | 54 |
| Planted errors that crashed the checks (counted as missed) | 0 | 3 |
| Filings that couldn't be read | 0 | 0 |

- The rules count only check 5 as meant to find errors in last year's numbers. Checks 1 to 4 also find many, because they add up that column too.

### Check 5, without EchoStar

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

|  | checks-v4 | checks-v3 |
|---|---|---|
| Filings flagged | 38 of 179 | 43 of 179 |
| False alarms by filing | 30 of 179 (16.8%), 12.3% to 21.8% | 35 of 179 (19.6%), 14.5% to 24.6% |
| Wrong individual flags | 253 of 275 (92%), 79.8% to 97.5% | 261 of 283 (92.2%), 81.8% to 97.5% |
| Owner's own check of the labels | not done, the owner chose to go on without it | not done, the owner chose to go on without it |
| Real flags: changed with no note found | 22 | 22 |
| Wrong flags: can't tell or no label | 4 | 4 |
| Errors planted in this year's numbers caught, all lines | 6 of 3364 (0.2%), 0% to 0.5% | 6 of 3364 (0.2%), 0% to 0.5% |
| Errors planted in last year's numbers caught, one per filing | 150 of 164 (91.5%), 87.4% to 95.1% | 149 of 164 (90.9%), 86.7% to 94.6% |
| Errors planted in last year's numbers caught, extra ones | 1627 of 2036 (79.9%), 78.2% to 81.5% | 1616 of 2036 (79.4%), 77.7% to 80.9% |
| Planted errors wrongly explained | 17 | 28 |
| Planted errors that couldn't be checked | 5 | 5 |
| Planted errors that crashed the checks (counted as missed) | 0 | 3 |
| Filings that couldn't be read | 0 | 0 |

- Without EchoStar, v4's false alarms by filing minus v3's, all five checks: -2.2 percentage points (-5 to +0.6).

### By size, all five checks, counts only

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

| Size | Filings | checks-v4: false alarms by filing | checks-v4: wrong individual flags | checks-v3: false alarms by filing | checks-v3: wrong individual flags |
|---|---|---|---|---|---|
| Accelerated | 56 | 10 | 135 of 139 | 12 | 144 of 148 |
| Large | 67 | 20 | 198 of 198 | 20 | 178 of 178 |
| Small | 57 | 15 | 78 of 100 | 17 | 97 of 119 |

- The owner's own check of the labels: not done, the owner chose to go on without it.

### By industry, all five checks, counts only

> **No person checked the judges' labels. The flag numbers (false alarms, wrong flags and real flags) are AI-judged only.**

| Industry | Filings | checks-v4: false alarms by filing | checks-v4: wrong individual flags | checks-v3: false alarms by filing | checks-v3: wrong individual flags |
|---|---|---|---|---|---|
| Banks and other finance | 15 | 4 | 10 of 10 | 4 | 10 of 10 |
| Construction and real estate | 15 | 3 | 10 of 14 | 3 | 11 of 15 |
| Energy and mining | 15 | 3 | 8 of 10 | 3 | 10 of 12 |
| Food and consumer goods | 15 | 3 | 42 of 51 | 4 | 49 of 58 |
| Health | 15 | 3 | 38 of 38 | 5 | 55 of 55 |
| Industrial | 15 | 3 | 6 of 7 | 3 | 10 of 11 |
| Insurance | 15 | 7 | 111 of 111 | 6 | 73 of 73 |
| Other services and farming | 15 | 4 | 10 of 12 | 5 | 17 of 19 |
| Retail and wholesale | 15 | 4 | 11 of 15 | 3 | 10 of 14 |
| Technology | 15 | 2 | 35 of 35 | 3 | 38 of 38 |
| Transport and communications | 15 | 2 | 96 of 98 | 3 | 98 of 100 |
| Utilities | 15 | 7 | 34 of 36 | 7 | 38 of 40 |

- The owner's own check of the labels: not done, the owner chose to go on without it.

### Filings that couldn't be read

None.

### Limits

No small insurers: the 5 places for them went to large companies, so this says nothing about small insurers. Only 1 of the 5 mid-size utilities is really mid-size.

Two funds are included, Grayscale Litecoin Trust and Teucrium Commodity Trust. They aren't ordinary companies.

EchoStar has the same controlling owner as CONX, a company used while making the checks. Every table is also shown without it.

Only companies listed today and only 10-Ks filed in 2024. "No known corrections" doesn't prove a filing is right.

Claude wrote the checks and also judged the flags, and both rounds were done by the same AI model.

Planted errors change one number. Real mistakes often change several that still agree with each other.
