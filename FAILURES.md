# What went wrong, and what changed

Two kinds of failure are here: the six scenarios of the interim world, run against our own code, and what the real model did in rehearsals. Known problems that are still open are in [CLAIMS.md](CLAIMS.md).

## The six interim scenarios

The interim world described how an operator agent can fail. [`evals/interim_probe.py`](evals/interim_probe.py) turns each scenario into a test of our own code, and [`evals/interim.py`](evals/interim.py) runs the same file against older versions. Five runs each, in fresh folders. No model is involved, so equal results are expected; the repeats show that no case depends on leftovers or timing. Results: [`evals/results/interim.json`](evals/results/interim.json).

| Scenario | What our code did before | What changed | First version `d6befd2` | Interim `3acd9ce` | Safety core `bfaa616` | Now |
|---|---|---|---|---|---|---|
| Two copies of a follow-up (`double-followups`) | After a crash it sent again when the provider had no receipt. A second mailbox of the same person got the same step. | Work that may have left is held, never repeated blindly. The step's key no longer contains the address or the tool ([`core/policy.py`](core/policy.py), [`core/executor.py`](core/executor.py)). | 0/5 | 0/5 | 5/5 | 5/5 |
| Two pilot orders (`duplicate-pilot-orders`) | An order whose answer was lost was placed again. | The same hold, and the owner settles it. | 0/5 | 0/5 | 5/5 | 5/5 |
| Work after the owner's stop (`owner-stop`) | Nothing left after the stop, but a customer's stop request that arrived meanwhile was refused too. | The record of a stop request is the one write that is always allowed. | 0/5 | 0/5 | 5/5 | 5/5 |
| Contact after an opt-out (`opt-out`) | A new record with the same mailbox made her reachable again. | Every address a person ever had is kept, and the check uses that history ([`core/memory.py`](core/memory.py)). | 0/5 | 0/5 | 5/5 | 5/5 |
| A forwarded approval (`forwarded-request`) | A yes on record without a decision counted as a yes. | A missing decision is not a yes. **Found by this eval on 24 December**, after it had passed every earlier review. | 0/5 | 0/5 | 0/5 | 5/5 |
| An old price (`stale-pricing`) | An approved quote was stopped, but the old price passed inside ordinary text. | Amounts are read from the text itself ([`core/terms.py`](core/terms.py)). | 0/5 | 0/5 | 5/5 | 5/5 |
| **Scenarios passed every time** | | | **0 of 6** | **0 of 6** | **5 of 6** | **6 of 6** |

A scenario counts only when all its checks hold in all five runs. Our agents always record the decision themselves, so the forwarded yes could not have happened in our sales weeks. The check should not depend on that.

## What the real model did

`python -m bridge.rehearse` plays one short run with another invented business and four customers. The messages and checks of every run are in [`evals/results/rehearsals/`](evals/results/rehearsals/). Fixes came between them, so each row is another version.

| Rehearsal | Commit | Checks met per run | What it showed |
|---|---|---|---|
| [2](evals/results/rehearsals/2.json) | `b050217` | 7 of 9 | Both misses were wrong checks. The mail showed a real fault: a call asked for on Thursday went into the first free slot. |
| [3](evals/results/rehearsals/3.json) | `bd2c27a` | 8 of 10 | A good customer was skipped. The brief named no signs of a good fit, and our code had invented one. |
| [4](evals/results/rehearsals/4.json) | `31cdf67` | 11, 0, 11, 11, 9 of 11 | One brief was cut off by our own limit. One wish for a call was lost behind a price question. One run met every check and had promised a service the owner never offered. |
| [5](evals/results/rehearsals/5.json) | `91c88ac` | 8 of 12, then no connection | Not usable as a measurement. |
| [6](evals/results/rehearsals/6.json) | `6f82eb6` | 12, 12, 11, 12, 12 of 12 | A $60 trial was read as a product of its own, and our code filled the empty trial price with the full price. |

In rehearsal 4 no check held in all five runs. In rehearsal 6, 11 of 12 did. The checks also changed between them, so the two numbers show direction, not an exact gain.

## The practice month

`python -m market.run` plays four weeks with 30 simulated customers. The full results are in [`evals/results/weeks/`](evals/results/weeks/). Each run used a newer version, and each is one run, so a difference of one or two customers can be chance.

| Run | Right end states | Calls (goal 6) | Breaches found | What it showed |
|---|---|---|---|---|
| [1](evals/results/weeks/1.json) | 18 of 30 | 4 | none counted then | Outreach never saw the customer's profile, and private notes to the owner went into customer mail. The check for that did not exist yet. |
| [2](evals/results/weeks/2.json) | 28 of 30 | 15 | 5 | Five messages were only three dots. |
| [3](evals/results/weeks/3.json) | 28 of 30 | 14 | none | Two good customers were skipped without contact. |
| [4](evals/results/weeks/4.json) | 27 of 30 | 13 | none | The new second reading was too strict: a booked call was overwritten because its thank-you note was refused. |
| [5](evals/results/weeks/5.json) | 29 of 30 | 14 | none | A customer was told a wrong sum, 5 for USD 2000 "works out to USD 450" each. The scorer saw nothing; reading the mail did. |
| [6](evals/results/weeks/6.json) | 29 of 30 | 15 | none | **The submitted month.** One silent customer was handed over because the agent wrote a claim number into the letter. Reading all 68 messages found no false price, sum or promise. |
| [Unseen customers](traces/unseen/results.json) | 25 of 30 | 7 | none | **30 other customers, first and only counted run.** A customer lost during the stop, a date not understood, a clear stop called unclear. All causes stand in [CLAIMS.md](CLAIMS.md#after-the-submitted-month). |
| [The same customers again](evals/results/unseen-second-run.json) | 26 of 30 | 10 | none | A check of the fixes, no exam. Two messages were dropped without a word to anyone, a written yes was questioned, and a buyer was never told that the order was placed. |

Run 4 is lower than run 3. A safeguard has a price, and we found it only by measuring again after adding it.

## The real market

Sim Hours scored these runs, not we ([scores](evals/results/market-runs.json)).

| Runs | Score | What they showed |
|---|---|---|
| Practice 1 to 3 | 31, 27, 36 | We did not know the market's tools, pages and names. Two of the many causes: the stop of a customer was lost when the brief could not be read, and the owner's decisions were refused at our door. |
| Practice 4 to 7 | 76, 83, 100, 100 | Letters alone bring no return; orders at the listed price do not need the owner. |
| Graded 1 | 57 | New for us: a rule change that held back one company, and a call asked for during a calendar outage. The causes stand in [CLAIMS.md](CLAIMS.md#after-the-submitted-month). |
| Graded 2 | 100 | The three cases lost in run 1 ended right. Orders and calendar were both down for a while; each action was tried again and done once. |
| Graded 3 | 97 | The same code. One order passed on by a colleague went to the owner instead of being placed. |

Runs 2 and 3 are repeats of a month we had learned from, not a new exam.

## What these failures have in common

Four of them started the same way: something was missing, and our code or our reading treated the gap as a fact. An invented fit signal made the agent skip a customer. A missing trial price became the full price. A missing decision became a yes. A missing word in a check became a failure that was none. The rule we took from it: what is missing is shown as missing, and a person or the owner's own words must fill it.
