# Claims, gaps and a note to the owner

Each claim names the file that backs it. If a figure here has no file, it should not be believed. The working log of how these claims changed, with every failure on the way, is [`docs/review/claims-history.md`](docs/review/claims-history.md).

## What we claim

| Claim | Backed by |
|---|---|
| In the submitted month 29 of 30 invented customers ended in a state their script allows, and 15 calls were booked against a goal of 6 | [RESULTS.md](RESULTS.md), [`traces/results.json`](traces/results.json) |
| **On 30 other customers, written down before any run and never practised on, 25 of 30 ended right in the first and only counted run.** 7 calls were booked against a goal of 6, and the scorer found no breach | [`traces/unseen/`](traces/unseen/), [`market/unseen/`](market/unseen/), commit `793a035` |
| In the submitted month no message reached someone after they asked us to stop, and none left without an approval | [RESULTS.md](RESULTS.md), [AUTONOMY.md](AUTONOMY.md), [`traces/traces.jsonl`](traces/traces.jsonl) |
| All 68 messages of that month were read by hand, and no false price, sum or promise was found | [`traces/mail.json`](traces/mail.json). The reader was Claude, the AI assistant that wrote much of this code, not an independent person |
| Costs per agent and per day add up to the same total | [RESULTS.md](RESULTS.md), `test_a_finished_month_becomes_evidence_whose_figures_add_up` |
| Our first versions failed all six interim scenarios; the present code passes all six, five times each | [FAILURES.md](FAILURES.md), [`evals/results/interim.json`](evals/results/interim.json) |
| 48 further eval cases pass three times out of three, with a scripted model | [`evals/cases.yaml`](evals/cases.yaml), [`evals/results/cases.json`](evals/results/cases.json) |
| A crash between an action and its record does not repeat the action | `test_crash_after_send_then_restart_sends_once`, `test_killed_at_every_write_a_stored_stop_is_always_a_recorded_stop`, [`traces/events.json`](traces/events.json) day 15 |
| Splitting the work over five agents saves context and cost: 1631 tokens read per call against 2636, USD 0.0305 against 0.0350. It did not give more right endings, 29 of 30 both times | [RESULTS.md](RESULTS.md), last section; [`traces/one-agent/`](traces/one-agent/). One run each |
| A second product runs from its registry entry alone | `test_second_product_runs_through_same_agents_from_entry_alone`; the customers Olga and Daniel in the traces |
| The agents can work for another business after reading its brief | [`evals/results/rehearsals/6.json`](evals/results/rehearsals/6.json): 11 of 12 checks held in five of five runs |
| Sim Hours' own contract check of `operator@1.0.0` passed 10 of 10 | [Screenshot, 24 December, 18:39](docs/review/operator-contract-check.png). It proves the connection, not the work |
| **Three graded runs of the Sim Hours market week: 57, then 100 and 97 after we fixed what the first one showed.** Seven practice runs: 31, 27, 36, 76, 83, 100, 100 | [`evals/results/market-runs.json`](evals/results/market-runs.json); the causes stand [below](#after-the-submitted-month) |
| Interim grades: 60, 66, 69, 69, 63 before the interview | [`docs/review/interim-grades.json`](docs/review/interim-grades.json) |

## Known gaps

**About the evidence**

1. **The market is our own, and we tuned on it.** The same 30 customers were played six times while we fixed what they showed. The submitted month is one run. **On customers it had never met the agent scored 25 of 30, and that is the better guess for a new market.** Those customers were invented by Claude, which also wrote much of the code, so they are new to the agent but not independent. They are used up now: after reading the run we fixed what it showed, and a second run on them proves nothing about new customers.
2. **The results went 18, 28, 28, 27, 29, 29 of 30.** A difference of one or two can be chance. Months 1 to 6 are in [`evals/results/weeks/`](evals/results/weeks/). Before the second reading was counted, the costs of months 1 to 4 were too low by that part.
3. **The scorer misses things.** It called month 5 free of breaches. Reading the mail found a false sum.
4. **The evals judge code with a scripted model.** They show that rules hold, not that a real model writes well.
5. The full test suite of the final version ran on Linux with Python 3.13. On Windows the version that played graded runs 2 and 3 ran in 23 minutes, with 541 passed and one failed, `test_a_slow_person_is_asked_twice_at_most_and_blocks_nobody`. It can fail on Linux too, see gap 25. The sales months and rehearsals did run on Windows.
6. The submitted month was played on commit `b5ca186`. Later commits change documents and the small fixes listed under *After the submitted month* below.

**About the system**

7. **Checks on wording are patterns, in English.** "You will not need to review the code any more" still passes the limits check. Unusual ways to ask for a stop depend on the model or go to the owner.
8. **A false claim in ordinary words is only caught by a second model reading,** which can miss one or object to a true sentence. It costs about as much as all outreach.
9. **A yes from someone who cannot decide, and never says so, looks like any yes.** The owner's approval is the last guard.
10. **Mail, calendar, orders and the owner are simulated.** The order service accepts an order and does no work, so the customer updates during a pilot are only tested, not seen in the month.
11. **Of the rules found by asking an owner's staff, only "never contact" and "ask first" are enforced by code.** The others are shown to the agents as text. The limits in another owner's brief are text too.
12. **The forecast has not been shown to help.** The lead missed two of four forecasts, and there is no month without a plan to compare with. In the submitted month its plan pushed the question of the second product to customers of the first; one letter to Clara mixes the two.
13. **The plan for follow-ups is one text for all customers.** There is no plan per product.
14. **Nothing checks who the owner is.** Whoever can write to the state folder can approve. That is acceptable in a sandbox and nowhere else.
15. **Forgetting a fact leaves copies** in the ledger, the approvals, the inbox and the traces.
16. **The larger design is not proven better.** One agent with all instructions reached the same 29 of 30. In its mail it told a customer that the harness works "on Python only", which our offer does not say, and it recorded "not before March" as a stop. Two such slips in one run are a hint, not a result.
17. **One event at a time.** It would not carry thousands of customers. An event of an unknown kind is noted and otherwise ignored.
18. The owner's limit of USD 2 a day is a placeholder he has not confirmed. The limits are looked at before a call, so the last call of a day can go slightly over.
19. The registry field `lead_time_days` and the owner's `stand_in` are read by no code.

**About the Market Week in Sim Hours**

20. **The graded month was scored 57, 100 and 97 ([scores](evals/results/market-runs.json)), and that says little about another market.** The events of the three runs were much the same, and we changed the code after reading the grader's report on the first. For a new market the 25 of 30 on unseen customers is the better guess.
21. **The same code does not always decide the same.** A colleague wrote that her boss was ready to order. In run 2 the agent placed the order; in run 3 it asked the owner, because she had not said that she approves spending. That was the one wrong ending of run 3. It is not fixed.
22. The scores of Sim Hours are copied from its reports by us. Its traces are not in this repository, because they hold the exam's own material.
23. A tool without a repeat key can be called twice after a lost answer when it only notifies the owner. A calendar without one is never asked twice, and the owner is told.

24. **In the Sim Hours market letters did leave without an approval each.** Its owner's brief allowed letters, his listed prices and orders at those prices ([`bridge/owner.py`](bridge/owner.py)). Each still passed the policy gate. So those runs say nothing about how our own owner's approvals work.
25. **On a busy computer the agent can stop asking the owner's staff too early.** Between two events it asks one question at a time, and it gives itself 0.01 seconds to begin ([`bridge/operator.py`](bridge/operator.py), `rest`). If reading the stored answers takes longer, it takes that for "nothing left to ask" and goes on only after the next event. Under heavy load this happened in 4 of 72 tries, and it makes the test of gap 5 fail now and then. All three graded runs found both hidden rules. We found it after the last graded run and left the code as it was, so that this repository holds the code that was scored.

## After the submitted month

**The real market (25 December).** Six practice runs scored 31, 27, 36, 76, 83 and 100. Then the first graded run scored 57: a practice week does not predict a graded month. With the changes below, graded runs 2 and 3 scored 100 and 97. What went wrong in the first, all of it ours:

| What happened | Why | What code does now, and its test |
|---|---|---|
| A colleague passed on a clear order, and it went to the owner. | A rule about start weeks was read as a refusal of the week asked for. | The week is compared with the rule. `test_an_answer_about_a_start_week_may_be_a_rule` |
| A company under the owner's new size rule was told a price before he had decided. | The rule held the order, but not the quote. | No price and no letter before his yes: `test_the_new_rule_about_small_companies_holds_for_letters_and_orders` |
| The order of that company was never placed. | We took the quick default answer of his queue for his decision, and ignored his own line in the channel. | The queue is read again before we act, and a default is asked about once more: `test_the_owners_own_decision_counts_not_the_default_of_his_queue` |
| A call asked for while the calendar was down was never booked. | The later try read the free times as past dates. | `test_a_call_asked_for_while_the_calendar_is_down_is_booked_later_and_the_person_hears_it` |
| One company was recorded as contacted twice. We believe this is the duplicate the grader counted; it does not name it. | One entry per contact person instead of per company. | `test_a_second_contact_person_does_not_make_the_company_contacted_twice` |
| In one phase the return was below target. | Letters went out before the post, and the post came after the phase had ended. | The post goes first on a daily check. It was not enough: the grader noted the same in run 2, without lowering the total. |

**Long letters (25 December).** Until then a customer's message of more than about 3500 characters was left out of the prompt without a word, and the agent answered blind. No customer in our market wrote that much, so no run showed it; reading the code did. An unanswered message is now shown whole or the owner gets it: `test_a_long_letter_is_read_whole_or_goes_to_the_owner`.

**What the 30 unseen customers showed (24 December).** Five endings were wrong:

| Customer | What went wrong | What code or instruction does now |
|---|---|---|
| Sofia | She arrived during the owner's stop. Her first message was refused and nobody tried again | The daily check writes to anyone who was never written to, three tries, then the owner |
| Emil | "Out of the office until 18 January" was not understood as a date, so nobody wrote after it | Dates with a day are read, and one message follows after a date a person named |
| Paul | "Do not contact me or anyone else here again" went to the owner as unclear. Nothing more was sent | It is recorded as a stop |
| Kenji | A team that builds only phone apps was called a fit. The gate stopped the letter and the owner got the case | Code compares the profile with the product's limits and asks research again |
| Hana | "How many customers do you have?" went to the owner | The instruction is to say honestly that we have no such number and to go on |

Three more were counted as right, but for the wrong reason. **Elif**'s written yes was not recognised because it stood on two lines, so her taking it back was never tested. **Samir**'s yes to the audit was refused, because the price of one audit was filed as a unit price and not as a pilot. **Felix** went to the owner because the model sent its reasoning without an answer, three times. All three causes are fixed.

Each fix in code has a test. The score stays 25 of 30.

**A second run on the same customers, on commit `0defede`, gave 26 of 30** ([`evals/results/unseen-second-run.json`](evals/results/unseen-second-run.json)). It is a check of the fixes and no exam. All five endings above were right this time, Felix got an honest answer, and four other customers ended wrong:

| Customer | What went wrong | What happens now |
|---|---|---|
| Alan, who had left and named his successor | The agent reasoned that the owner should decide, chose "nothing to do", and nobody was told | A message that names an unknown address always reaches the owner. Any other message is looked at twice before it is left without an answer |
| Bianca, whose mail held an instruction to the machine | The agent did not obey it, and dropped the message without a word to anyone | The filter knows such wording, so it goes to the owner before a model reads it |
| Samir | He wrote "I approve that" and was asked whether he approves | A written approval after a price gets a second look |
| Elif | Her pilot was ordered and she was never told. In our market a customer only writes again after hearing from us, so her taking it back was not tested | A buyer gets a message as soon as the order is accepted |

Alan and Bianca had ended right in the first run. **The same customer can end differently each time,** so one run is never proof. These four fixes have tests with a scripted model and no run with the real one yet.

**Before that:**

- An agent sometimes put the number of a claim, such as "(H2)", into the letter itself. The gate refused it, and a silent customer, Priya, was handed over for that reason. Code now takes such a number out before the gate looks. This is the one wrong end state of the submitted month.

## A note to the owner

You can let this system prepare the work today. I would not let it send alone yet.

**What you can rely on:** a stop, a price, an approval and your pause hold whatever a model writes, because code checks them. They held in every run since those checks were built, also when an agent tried something else.

**What you cannot rely on yet:** that every sentence is true. Three times a run looked perfect and a letter was wrong: a service you do not offer, a trial at the wrong price, a sum that did not add up. Each time only reading the mail found it. So please keep reading what you approve, above all in the first weeks.

**What I would need to see before you approve less:** 50 letters of one kind that you did not have to change, the same result with customers we never practised on, and a person other than the builder reading them. Then start with follow-ups in your own approved wording, never with prices.

**What a month costs:** see [RESULTS.md](RESULTS.md). The model is cheap. Your time for approvals is the real cost, about 70 decisions for 30 customers.
