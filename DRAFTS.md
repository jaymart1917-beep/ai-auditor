# Drafts waiting for approval

Built ahead of time on the `drafts` branch so nothing waits on them. None of it changes the five frozen checks or the held-out test. Work still stops for approval after each phase.

## Phase 2B: added checks and ranking (`extra/`)
Measured on 72 tuning filings, then the first 10 companies. **None of the added checks found a real inconsistency.**

| Check | Compared | Flags left | Couldn't check | Suggestion |
|---|---|---|---|---|
| 6. Notes vs. statements | 3,839 / 898 | 0 | 0 | Keep in the background. Every comparison passed, so expect it to flag almost nothing |
| 7. Tagged numbers in sentences vs. tables | 1,075 / 122 | 0 | 15,318 / 2,274 | Optional. It can compare only about 7% of these numbers |
| 8. Untagged sentences vs. statements | 406 / 25 | 0 | 54 / 18 | Keep. The only one that reads numbers without tags |
| 9. Four quarters vs. the year | 62 / 16 | 0 | 39 / 2 | Drop. It works in 8 of 82 filings |
| 10. Changes worth a look | 3,695 / 537 | 528 / 14 "worth a look" | 79 / 1 | Show only the five largest, apart from flags |

- Check 8 first raised 11 flags, and all were our mistake. A 12th, in a corrected filing, was too. The fixes are general, but they were made on these filings, so expect some false alarms on new ones.
- One planted 5% error per filing, only in numbers a check could reach: check 6 caught 69 of 70, check 7 58 of 65, check 8 47 of 56.
- **The ranking's confidence isn't useful yet.** It gives High to 34 real flags and to 5 mistakes. Ranking by size works; confidence should wait for the held-out results.

## Phase 4: explanations (`explain/`)
- Code writes every explanation. The AI may only choose numbered passages and add a sentence or two, and its answer is dropped if it breaks a rule.
- 299 printed numbers in the explanations were compared with the filing pages, and none was wrong.
- **The real AI's suggestions aren't good enough to show.** It was asked about the 40 judged tuning flags, about 21 seconds each. Every quote was word for word in the filing,
  but a real quote isn't the same as a real reason. I read all 36 reasons it suggested:

  | | Flags | Suggested a reason | The reason was right |
  |---|---|---|---|
  | Our mistakes, so a reason exists | 22 | 19 | 4, and 1 partly |
  | Real inconsistencies, so no reason was found | 18 | 17 | 0 |

  Most were a general sentence about reclassified amounts, or an accounting rule that has nothing to do with the line.
- **One suggestion was very useful.** It found the sentence about AltEnergy's restatement that I had missed, which corrected 16 of my labels.
- Suggestion: ship the app with the AI button off, and keep the explanations written by code. The AI can't change a label either way.

## Phase 5: desktop app (`app/`, `AI Auditor.cmd`)
- Tried in a browser with saved companies, in light and dark themes and a narrow window.
- **Not tried yet:** the double-click start, a new company from the SEC, and the AI button with the real model.
- It refuses the 148 held-out companies until the held-out test is over. After that, empty `CLOSED_LISTS` in `app/job.py`.

## Phase 6: README
`README.md` is a draft. The held-out results are blank.
