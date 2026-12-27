# AI Auditor

AI Auditor checks whether the numbers in a public company's yearly report (its 10-K) agree with each other, and points out in plain English the ones that don't.
It runs on one Windows PC, costs nothing, and links every number to the filing it came from.

**The question it was built to answer:** can it catch real errors without raising false alarms on filings with no known corrections?

**The answer: no, not yet.** It caught about 92% of the errors planted in this year's numbers, but it raised far too many false alarms. In the final test, 45 of 180 filings (25%) had a false alarm,
and 411 of 437 individual flags (94.1%) were wrong. An AI judged those flags, and **no person checked it**.

So a flag means "worth a look" and nothing more. It doesn't mean that anyone did anything wrong. Not an audit opinion or investment advice.

![A report for NextEra Energy: a one-sentence summary, a bar of outcomes, and the first flags](docs/report.jpg)

## Why it exists
A 10-K holds hundreds of numbers, and many are printed more than once or add up to others. When two that should agree don't, it can be a rounding choice, a changed rule or a real mistake. Checking by hand
takes hours. This project set out to do that step automatically, show the evidence for each finding, and measure honestly how often it is right. The measuring turned out to be the most useful part: it showed
that an automatic checker can look convincing and still raise mostly false alarms.

## What it does
Type a company's name or ticker. The app reads its newest 10-K and the one before it, runs five checks, and shows a report.

| Check | Question |
|---|---|
| 1 | Do assets equal liabilities plus equity, including noncontrolling and temporary equity? |
| 2 | Do the lines add up to the totals? |
| 3 | Is net income the same on every statement? |
| 4 | Does ending cash agree between statements, including restricted cash? |
| 5 | Do last year's numbers match last year's filing? |

| The app shows | Meaning |
|---|---|
| Pass | The numbers agree, allowing for rounding |
| Explained | They differ, and a quote from the filing says why |
| Explained: Math only, no note found | The numbers account for the difference, but no note was found. Always counted separately |
| Worth a look | They don't line up, and no confirmed reason was found. The test files call this "Needs review" |
| Couldn't check | Something needed is missing. The reason is given, and nothing is guessed |

The report also has:
- **A summary in one sentence**, with a bar and a count of every outcome.
- **The flags in plain words**, each with both numbers, the difference, and links that open the exact spot in the filing.
- **The company at a glance:** sales, profit, cash and total assets, next to earlier years. These are for context and play no part in the checks.
- **The three full statements**, with a box to find a line, and a list of what the words mean.
- **Print or save as PDF.**

The app also has a dark and a light mode, and lists the companies you checked last. The theme and that list are saved in `data/app.json` on your PC and go nowhere else.

![The first screen: search by company name or ticker, recent checks, and what the app checks](docs/home.jpg)

Code does all the math, raises every flag and writes every explanation. No AI runs in the app.

## Running it
You need Windows, Python 3.11 and an internet connection. Download or clone this repository. Then, in its folder, once:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

Then double-click **`AI Auditor.cmd`**. The SEC asks automated tools for a contact email, so the app asks for one the first time. It is saved in `config.local.json`, which git ignores, and is sent only to
sec.gov. Closing the window closes the app.

To run the tests: `.venv\Scripts\python -m pytest`. Many need saved filings in `data/`, which aren't in git, so they fail on a fresh copy.

| Folder | What is in it |
|---|---|
| `app/` | The window, the report and the small local server |
| `auditor/` | Downloading from the SEC, reading the filings, and the five checks |
| `explain/` | The code that writes each explanation, and the switched-off AI |
| `phase3/` | Both tests: the companies, planted errors, judge labels and results |
| `extra/` | An experiment that didn't make it into the app |
| `tests/` | Automatic tests |

## Results
There were two tests, each run once on filings nobody had looked at. Each took equal numbers of filings from every industry and size.

> These samples do not represent the average public company. Every result describes these filings only.

**The flag numbers in both tests are AI-judged only, with no human check.** Claude, the AI that wrote the checks, also judged every flag, twice. In each test the project owner was given 10 flags to check and
no labels came back. The two rounds of judging agreed on more than 99% of flags, which shows the AI was consistent, not that it was right. Planted errors were counted by code, so they don't depend on the judging.

- **False alarm by filing:** a filing that was flagged, but has no real flag.
- **Wrong individual flag:** the pages agree, the filing explains the difference, or it can't be settled.
- **Planted error:** a number changed on purpose in a copy of the filing, to see whether the checks notice.

Brackets hold the 95% range.

### First test: checks-v3, 108 filings
It went badly on false alarms: **22 of 108 filings (20.4%) had a false alarm, and 100 of 108 individual flags (92.6%) were wrong.**

| AI-judged only, no human check | All five checks | Checks 1 to 4 | Check 5 |
|---|---|---|---|
| False alarms by filing | 22 of 108, 20.4% (14.8 to 25.9%) | 8 of 108, 7.4% (4.6 to 10.2%) | 16 of 108, 14.8% (10.2 to 20.4%) |
| Wrong individual flags | 100 of 108, 92.6% (83.6 to 97.4%) | 12 of 14, 85.7% (63.6 to 100%) | 88 of 94, 93.6% (85.7 to 97.3%) |
| Real flags | 8 | 2 | 6 |
| Errors planted in this year's numbers, caught | 1,903 of 2,087, 91.2% (88.8 to 93.4%) | 1,903 of 2,087, 91.2% (88.8 to 93.4%) | 0 of 2,087, not its job |
| Errors planted in last year's numbers, caught | 93 of 100, 93% (88.6 to 97%) | 89 of 100, 89% (83.5 to 94.1%) | 89 of 100, 89% (83.8 to 93.9%) |

### Final test: checks-v4, 180 filings
There was a second test because the first went badly. Check 5 was reworked using those same 108 filings, so they couldn't test it fairly any more. This one used 180 new filings, and its rules were
written down first. It was also agreed to be the last test, whatever it scored.

**45 of 180 filings (25%) had a false alarm, and 411 of 437 individual flags (94.1%) were wrong.**

| AI-judged only, no human check | All five checks | Checks 1 to 4 | Check 5 |
|---|---|---|---|
| False alarms by filing | 45 of 180, 25% (19.4 to 30.6%) | 22 of 180, 12.2% (8.3 to 16.7%) | 31 of 180, 17.2% (12.8 to 22.2%) |
| Wrong individual flags | 411 of 437, 94.1% (86.5 to 97.8%) | 64 of 68, 94.1% (84.3 to 100%) | 347 of 369, 94% (84.1 to 98.2%) |
| Real flags | 26 | 4 | 22 |
| Errors planted in this year's numbers, caught | 3,119 of 3,385, 92.1% (90.2 to 93.9%) | 3,119 of 3,385, 92.1% (90.2 to 93.9%) | 6 of 3,385, not its job |
| Errors planted in last year's numbers, caught | 161 of 165, 97.6% (95.6 to 99.4%) | 145 of 165, 87.9% (83.5 to 92%) | 150 of 165, 90.9% (86.8 to 94.6%) |

**checks-v4 was not shown to be better than checks-v3.** Both ran on the same 180 filings:

| All five checks. AI-judged only, no human check | checks-v4 | checks-v3 |
|---|---|---|
| False alarms by filing | 45 of 180, 25% (19.4 to 30.6%) | 49 of 180, 27.2% (21.7 to 32.8%) |
| Wrong individual flags | 411 of 437, 94.1% (86.5 to 97.8%) | 419 of 445, 94.2% (87.1 to 97.8%) |
| Errors planted in this year's numbers, caught | 3,119 of 3,385, 92.1% (90.2 to 93.9%) | the same |

The difference in false alarms by filing is 2.2 percentage points, but its range runs from 5 points lower to 0.6 points higher, so it could be nothing. The rule for "better" was set before the test. The app uses checks-v4.

- **The practice score was too hopeful.** On the 108 filings it was improved with, checks-v4 had false alarms on 12 of 108 (11.1%), with 36 of 44 individual flags wrong (81.8%). New filings gave 25% and 94.1%.
- **A few filings cause most of the wrong flags.** Five companies account for 258 of the 411, and EchoStar alone for 94. Without EchoStar: 44 of 179 filings (24.6%) and 317 of 343 flags (92.4%).
- **Many wrong flags have a reason in the filing that the app missed,** such as a merger, a new accounting rule or a corrected earlier year. In others the app added up or matched the wrong lines.

Everything is published: [final results](phase3/fair-results.md) and [every label with its reason](phase3/fair-flag-labels.csv), [first test's results](phase3/heldout-results.md) and
[its flags with quotes](phase3/heldout-flags.md).

## Limits
- **Expect false alarms.** Most flags in both tests were judged wrong.
- **No person has checked the flag numbers.** The AI that judged the flags also wrote the checks.
- **It can't see a wrong number that is carried through every statement.** Real corrections often look like that. Of the 4 corrected filings in the first test that the checks could test, they caught 2.
- **Planted errors are easier than real ones.** They change one number. A real mistake often changes several that still agree.
- It can't see errors no larger than the rounding, or a line that no total includes.
- "No known corrections" doesn't prove that a filing is right, so a flag judged wrong might be real, or the other way round.
- **Who was tested:** only companies still listed today, and only 10-Ks filed in 2024. The final test has no small insurers, only 1 of its 5 mid-size utilities is really mid-size, and it includes two funds.
- EchoStar has the same controlling owner as CONX, a company used while making the checks.
- **When a parent and its subsidiaries share one 10-K, expect wrong flags.** This is common for utilities. The checks can mix the subsidiary's numbers with the parent's, or expect the subsidiaries to add up to the parent. At NextEra Energy it took a subsidiary's change in cash for the parent's, and at PPL it treated three subsidiaries as if they were the whole company. The subsidiaries' own statements aren't checked.
- **It can miss "redeemable noncontrolling interests"** (a stake that sits between what a company owes and what its owners have), and then flag a balance sheet that does balance. NextEra Energy's 2024 balance sheet is an example.
- When a filing prints a number exactly in a table and rounded in a sentence, the checks sometimes use the rounded one, which makes that comparison looser. The report shows the exact one in its tables.
- Foreign companies and funds that don't file a 10-K can't be checked.
- A contract that is "amended and restated" can be mistaken for a note about restated numbers, which could wrongly mark something Explained.

## What didn't work
- **The AI as a checker.** In the first test it flagged 22 of 28 unchanged filings and caught 13 of 55 planted errors.
- **The AI as an explainer.** For 22 flags that did have a reason, it found the right one 4 times. Its button is off, and its code stays switched off in `app/job.py`.
- **Comparing four quarters with the year.** Only 8 of 82 filings printed what it needs, so it was dropped.
- **Checking the notes and sentences against the statements.** It found no real inconsistency in 82 filings, so it isn't in the app. The code is in `extra/`.

## How it was tested
- The plans were written before the filings were opened, with every later change dated: [PHASE3.md](PHASE3.md) for the first test and [FAIRTEST.md](FAIRTEST.md) for the final one.
- Companies were drawn by code from fixed rules, not chosen by hand.
- The versions of the checks are frozen by git tag (`checks-v1` to `checks-v4`) and fingerprint.
- Ranges are worked out by company, because the errors planted in one filing aren't independent.

**To score the first test again:** check out the tag `first-heldout-scoring` (commit a697504) and run `python -m phase3.heldout_score`. **To score the final test again:** run `python -m phase3.fair_score`. It
rewrites the results files without the "AI-judged only" notices, which were added by hand. Both need the saved filings and results in `data/`, which aren't in git.

## Credits
- Filings: SEC EDGAR.
- [Arelle](https://arelle.org) and Xule (Apache 2.0), and the [DQC rules](https://xbrl.us/dqc) by XBRL US, under their own terms and run unmodified. Used in the tests, not in the app.
- The AI in the experiments was Qwen3-8B, run in LM Studio.

## License
[MIT](LICENSE). Text quoted from the filings belongs to the companies that filed it.
