# AI Auditor

> **Draft.** The held-out results are blank until that test has been run once. Nothing here is final.

AI Auditor checks whether the numbers in a public company's 10-K hold together, and explains in plain English anything that doesn't.
It runs on one Windows PC, costs nothing, and links every number to the filing it came from.

**The question it was built to answer:** can it catch real errors without raising false alarms on filings with no known corrections?

It finds *inconsistencies*. It is not an audit opinion or investment advice, and a flag doesn't mean anyone did anything wrong.

## What it checks
| Check | Question |
|---|---|
| 1 | Do assets equal liabilities plus equity, including noncontrolling and temporary equity? |
| 2 | Do the subtotals add up? |
| 3 | Is net income the same on every statement? |
| 4 | Does ending cash agree between statements, including restricted cash? |
| 5 | Do last year's numbers match last year's filing? |

Each result gets one label:

| Label | Meaning |
|---|---|
| Pass | The numbers agree, allowing for rounding |
| Explained | They differ, and a quote from the filing says why |
| Explained: Math only, no note found | The numbers account for the difference, but no note was found. Always counted separately |
| Needs review | They differ and nothing found explains it |
| Couldn't check | Something needed is missing. The reason is given, and nothing is guessed |

**Code does all the math and raises every flag.** The AI (qwen3-8b, running locally) may only explain a flag. It can't add, remove or relabel one, and every
quote is checked word for word against the filing.

## Results

### Held-out test: the real score
*Not run yet.* 108 filings with no known corrections, 40 corrected filings and 2,268 planted errors were set aside before any tuning. They are opened once, and
nothing is changed because of what they show.

### Tuning set: expect these to be too good
The checks were adjusted while looking at these 72 filings, so the held-out score will probably be lower.

> This sample does not represent the average public company. It takes equal numbers from each industry and size.

| checks-v3 | Result |
|---|---|
| Planted errors caught, all lines | 438 of 463 (95%) |
| Planted errors caught, lines the checks are meant to cover | 431 of 456 (95%) |
| Filings flagged | 8 of 72 |
| Flagged filings with no real inconsistency | 0 of 72 |
| Individual flags that were wrong | 22 of 40 (55%), 20 of them in one filing |

- Of the 8 flagged filings, 3 contain numbers that contradict each other. In the other 5, a prior-year number changed and no note was found, which is weaker evidence.
- Smaller errors are harder: 86% of 1% errors were caught, against 99% of 20% errors.
- One planted number at a time is easier to catch than a real mistake, which often changes several numbers that still agree with each other.

### Real corrected filings
Of the 20 corrected filings in the tuning set, 15 had a real correction. **All 15 were outside what these checks can test:** the wrong numbers still agreed with each
other. Six of the 15 were flagged anyway, for other reasons, and those don't count as catches.

## Limitations
- **It can't see a wrong number that is carried through every statement,** and most real corrections look like that.
- It can't see errors no larger than the rounding in the numbers added up, or a line that no total includes, such as cash paid for interest (check 5 covers those for prior years only).
- "No known corrections" doesn't prove that a filing is right.
- Only companies still listed when the sample was drawn are in it, apart from the corrected filings, so failed companies are missing.
- Subsidiaries that share a filing with their parent aren't checked.
- Contract wording such as "amended and restated" can be mistaken for a note about restated numbers, which could wrongly mark a flag Explained. This was found after the checks were frozen, so it wasn't changed.
- The person who wrote the checks (Claude, an AI) also judged the flags. Every judgment is published with its quotes and links so that anyone can disagree.

## What didn't work
- **The AI as a checker.** On 14 tuning filings, the better of two setups caught 3 of 14 planted errors and raised false alarms on 11 of 14 unchanged filings.
  That's why it only explains flags and never raises them.
- **Letting the AI think longer.** It copied sums out digit by digit, doubted itself and ran out of room. With a limit, it hit that limit in all 28 runs.
- **The first version of the checks.** checks-v1 flagged 30 of 72 filings, and 23 of those had no real inconsistency. General fixes brought that to 0, but 7 of the last 10
  fixes affected only one filing each, so tuning can't show that they help elsewhere.

## How it was tested
The full plan, written before the data was downloaded, is in [PHASE3.md](PHASE3.md), with every later change dated. In short:
- Companies were drawn by a hash, not chosen by hand, and split into tuning and held-out sets before testing.
- "Caught," "false alarm" and how flags are judged were all defined before the held-out set was opened.
- The three versions of the checks are frozen by git tag and fingerprint.
- Error margins are calculated by company, because errors planted in one filing aren't independent.
- The same filings are used to compare my checks, the free DQC rules, the AI alone, and my checks combined with DQC.

## Running it
*To be written when the app is approved.* It needs Windows and an internet connection for new companies. The SEC asks automated tools for a contact email, which stays in a
file that git ignores and is sent only to sec.gov.

## Credits
- Filings: SEC EDGAR.
- [Arelle](https://arelle.org) and Xule (Apache 2.0).
- [DQC rules](https://xbrl.us/dqc) by XBRL US, under their own terms and run unmodified.
- The AI model is Qwen3-8B, run in LM Studio.
