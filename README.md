# Payments Reconciliation & Fraud Detection Pipeline

![CI](https://github.com/aniketchahar100-ctrl/fraud-detection/actions/workflows/ci.yml/badge.svg)

**[Live dashboard](https://fraud-detection-qkhxyrnih7yc5zgdz3hqz3.streamlit.app/)**

An end-to-end data pipeline for Indian digital payments. It simulates 90 days of UPI and card
payments, **reconciles every rupee against the bank's settlement files**, **flags fraud** with SQL
rules and a machine-learning model, and shows the results on a dashboard. Mistakes and fraud are
planted on purpose and recorded in an answer key that the pipeline never sees, so every result is
graded, not guessed.

| | Result |
|---|---|
| Payments simulated | 517,425 attempts at 150 merchants, 21 Sep to 19 Dec 2026 |
| Reconciliation | **5,593 of 5,593** planted breaks found, with the right type and rupee amount, **0 false alarms** |
| Fraud detection | Rules + model catch **74.4%** of fraud payments and **75.5%** of the stolen money, at about 92 alerts a day |
| RBI refund deadline | Daily recon refunds all **1,629** customers charged for a failed UPI payment within RBI's T+5 limit; weekly recon would owe them **₹4.24 lakh** |
| Fraud review budget | Reviewing about **380** alerts a day instead of 92 would save an estimated **₹5.5 lakh more a month**, after paying the extra analysts |
| Quality | 133 Python tests, 109 dbt tests, 10 data-quality checks per bank file, CI on every push |
| Rebuild | `make all` recreates everything from nothing in about 2 minutes |

![Dashboard overview](docs/dashboard-overview.png)

---

## What it does

1. **Simulate** a payments business: customers, merchants, UPI and card payments with realistic
   peaks (evenings, salary days, Dasara, Dhanteras, Diwali), failures and retries, refunds,
   chargebacks, and the bank's daily settlement files with T+1 / T+2 settlement on banking days only.
2. **Ingest** each bank file into DuckDB through 10 data-quality checks. A bad file is quarantined,
   not loaded, and loading the same file twice changes nothing.
3. **Reconcile** our records against the bank's, line by line, and label every mismatch:
   never paid, paid twice, paid in parts, wrong fee, paid late, or charged when we said the
   payment failed. Each break carries its rupee value and what to do about it, and the costliest
   one is checked against RBI's refund deadline.
4. **Detect fraud** with four explainable SQL rules and a gradient-boosted model trained on
   chargebacks, the labels a real company actually has, then work out how many alerts a day are
   worth paying analysts to review.
5. **Serve** the results on a Streamlit dashboard; **orchestrate** it all with Dagster; **test** it
   on every push with GitHub Actions.

## Architecture

```mermaid
flowchart LR
    subgraph sim [Simulator]
        G[Python + Faker<br/>seeded, configurable]
    end
    G --> O[(Our records<br/>payments, refunds,<br/>chargebacks)]
    G --> B[(Bank settlement files<br/>one per banking day)]
    G -.-> K[(Answer key<br/>planted breaks and fraud)]
    O --> I[Ingest<br/>10 quality checks<br/>bad files quarantined]
    B --> I
    I --> W[(DuckDB)]
    subgraph dbt [dbt]
        S[staging] --> N[intermediate<br/>banking calendar,<br/>expected settlement,<br/>fraud features]
        R[seeds<br/>fee rate card, holidays,<br/>city coordinates] --> N
        N --> M[marts<br/>fact, dimensions, KPIs,<br/>recon, fraud alerts]
    end
    W --> S
    N --> ML[Fraud model<br/>scikit-learn]
    M --> X[Export<br/>0.6 MB Parquet]
    ML --> X
    X --> D[Streamlit dashboard]
    K -.-> E[Grading<br/>precision and recall]
    M -.-> E
    ML -.-> E
```

Solid lines are the pipeline; dashed lines are grading, which is the only code that reads the answer key.
Dagster runs every box as an asset, with each dbt test as a check on its model:

![Dagster asset lineage](docs/dagster-lineage.png)

**Stack:** Python 3.12, uv, Faker, DuckDB, dbt-core + dbt-duckdb, scikit-learn, Dagster,
Streamlit + Altair, pytest, ruff, GitHub Actions, Make. All free and open source.

## Quick start

Needs macOS or Linux, `make`, and [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`).

```bash
git clone https://github.com/aniketchahar100-ctrl/fraud-detection.git
cd fraud-detection
make all           # install, simulate, load, transform, model, grade, export (about 2 minutes)
make dashboard     # the dashboard on http://localhost:8501
make orchestrate   # Dagster on http://localhost:3000: lineage, runs, checks, daily schedule
make help          # every command, one line each
```

Every rate (volumes, success rates, fees, refund and fraud rates, festival spikes) lives in
[`config/settings.yaml`](config/settings.yaml), each with a comment saying what it means.

---

## Business findings

### Reconciliation: 98.85% of lines matched; ₹70.14 lakh needed attention

![Reconciliation page](docs/dashboard-reconciliation.png)

| Break | Count | Money at stake | What it means |
|---|---|---|---|
| Charged, but we said failed | 1,629 | ₹26.46 lakh | The bank timed out, so we showed "failed", but the customer was debited |
| Paid late | 1,399 | ₹22.67 lakh | Right money, after the banking day it was due |
| Never paid | 933 | ₹12.39 lakh | Due, but missing from every bank file: the bank owes us |
| Paid twice | 466 | ₹6.79 lakh | The bank paid the same payment twice |
| Paid in parts | 466 | ₹1.65 lakh | Two parts on different days; the late part is the risk |
| Wrong fee deducted | 700 | ₹17,331 | Small money, but a systematic billing error to dispute |

- **The costliest break is a customer problem, not a bank problem.** When a UPI payment to a
  merchant fails but the customer is debited, RBI requires the money back within T+5 days, or the
  customer is owed ₹100 a day ([RBI, 2019](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=11693)).
  See the refund clock below.
- **We hold more money than we should (₹33.25 lakh) than the bank owes us (₹12.57 lakh).**
  Duplicates and debited-but-failed payments must be returned, not counted as revenue.
- **Count and value tell different stories.** Wrong fees are 700 breaks but only ₹17,331. The work
  queue is sorted by money so analysts start where it matters.
- Every refund (17,498) and chargeback (1,380) reconciled exactly.

### The RBI refund clock: why recon runs every morning

We only find a "charged, but we said failed" payment when a bank file pays us for it, so how often
reconciliation runs decides how much of RBI's 5 days is left to refund the customer:

| Recon runs | Refunds after the T+5 deadline | Compensation owed to customers | Days to refund, average |
|---|---|---|---|
| **Daily (this pipeline)** | **0** of 1,629 | **₹0** | 3.4 |
| Twice a week | 588 (36.1%) | ₹70,100 | 4.9 |
| Weekly | 1,253 (76.9%) | ₹4.24 lakh | 7.5 |

![RBI refund clock](docs/rbi-refund-clock.png)

- **Weekly recon would leave 77% of these customers waiting past RBI's deadline** and owe them
  ₹4.24 lakh in compensation, on top of the ₹26.46 lakh that has to go back to them anyway.
- **Even daily recon leaves no slack for 113 payments (7%):** all were paid on a Friday and settled
  on Monday, after a bank-closed Saturday. Work this queue by RBI deadline, not by amount; the
  dashboard's work queue shows each payment's "refund by" date.
- Assumes recon sees a bank file the morning after its date and the customer is refunded a day after
  recon flags it. Both are dbt vars, next to the RBI rule.

### Fraud: rules and the model are strongest together

![Fraud page](docs/dashboard-fraud.png)

Graded on the most recent month (20 Nov to 19 Dec 2026, 164,762 payments, 1,505 of them fraud),
with the rules and the model given the same review budget:

| Approach | Alerts | Fraud caught | Stolen money caught | Precision |
|---|---|---|---|---|
| SQL rules | 1,946 | 60.3% | 71.4% | 46.7% |
| ML model, same number of alerts | 1,946 | 70.4% | 40.0% | 54.5% |
| **Rules + model** | 2,774 | **74.4%** | **75.5%** | 40.4% |
| ML model with perfect labels (not possible in real life) | 1,946 | 74.8% | 58.8% | 57.9% |

- **The model finds more fraud; the rules find more money.** At the same workload the model
  catches 17% more fraud payments, but only 40% of the stolen money against the rules' 71%, because
  big unusual-amount fraud is where the rules shine. Running both covers about 75% of each.
- **Unusual-amount fraud is the hardest (24% caught):** it hides among genuine electronics
  purchases, which are large for everyone. Velocity, impossible-travel and new-device fraud are
  81-100% caught.
- **Learning from chargebacks has a cost.** Real fraud labels arrive weeks late and cover only part
  of the fraud. Compared with perfect labels, that costs 4.4 points of recall (70.4% vs 74.8%) and
  19 points of the money caught (40.0% vs 58.8%).
- **Labels are cut off when the test month starts.** 377 of the 1,030 fraud disputes on training
  payments were raised after that day, so the model learns only from the 653 known by then. An
  earlier version used all of them; a test now fails if that look-ahead bias comes back.
- Model ranking quality (PR-AUC) is 0.69, against 0.009 for random guessing.

### The business case: review more alerts

Each alert costs about **₹50** to review: an analyst's time, from the ₹4.4 lakh average fraud
analyst salary in India ([Payscale, 2026](https://www.payscale.com/research/IN/Job=Fraud_Analyst/Salary/ac071317/Early-Career))
plus about 35% overheads, at 10 minutes an alert. A fraud payment that is reviewed is assumed
stopped. Working through alerts in order (rule alerts first, then the model's riskiest picks):

| Alerts reviewed a day | Stolen money stopped | Analysts needed | Net savings a day |
|---|---|---|---|
| 92 (today: rules + model) | 75.5% | 2.2 | ₹1.67 lakh |
| 285 | 87.4% | 6.8 | ₹1.85 lakh |
| **382 (best)** | **89.9%** | 9.1 | **₹1.86 lakh** |

![Review budget](docs/review-budget.png)

- **It pays to review more.** Going from 92 to 382 alerts a day saves an estimated **₹5.53 lakh more
  a month** after paying the extra analysts: each extra fraud stopped is worth far more than a ₹50 review.
- **A cheaper first step gets most of it.** The curve is flat near the top: 285 a day (7 analysts)
  already gets 90% of the gain.
- **It depends on the review cost.** At ₹100 a review (2x the estimate) the best budget is still 289 a
  day. At ₹200 (4x) it falls to 93, about where the team is today, so measure the real cost first.
- **This is a best case.** The best budget was picked on the same month it was measured on, using the
  answer key. At 382 a day only 11% of alerts are fraud, and the nuisance to genuine customers isn't priced in.

### Operations

- UPI succeeds more often than cards: **91.1% vs 86.1%** of attempts. Many customers retry within
  a minute, which also inflates attempt counts.
- The busiest day was **7 Nov (Choti Diwali): 8,869 attempts, 1.6x a typical day.**
- Chargebacks arrive weeks after the payment, so the newest frauds in the training data still look
  normal to the model, as they would in real life.

---

## Design decisions and why

| Decision | Why | Considered instead |
|---|---|---|
| **DuckDB** as the warehouse | Columnar and fast for analytics, a single file, zero setup, free | PostgreSQL: a server to run, slower for this workload |
| **Money as whole paise** (integers), fees rounded half-up | Floating point can't hold 0.10 exactly, so totals drift; banks round half-up, Python's `round()` doesn't | Floats; decimals in Python |
| **Bank files land as raw text**, typed only in dbt staging | What the bank sent is kept exactly; quality checks run on the raw text | Typing on load, which silently drops bad values |
| **Quarantine bad files**, don't fail the whole load | One broken file shouldn't stop 71 good ones; the log says why it failed | All-or-nothing loads |
| **Idempotent loads** via a load log | Re-running a morning's load is always safe | Hoping nobody runs it twice |
| **The bank's rules as dbt seeds**, separate from the simulator's config | Reconciliation must not agree with the simulator by construction; a test fails if the two drift | Reading the simulator's settings |
| **FULL OUTER JOIN**, one row per (transaction type, RRN) | Keeps lines only we have *and* lines only the bank has; a chargeback reuses its sale's RRN | LEFT JOIN, which loses the costliest break |
| **PENDING** before MISSING | A payment due after the latest bank file isn't late yet; without this every morning raises false alarms | Flagging every unmatched line |
| **Point-in-time fraud features** in one dbt model | Each feature uses only earlier payments, as a live check would; rules and model share one definition; a test proves no future data leaks in | Features computed separately per tool |
| **Chargebacks as training labels**, time-based split, labels cut off at the split | What a real company has on the day it trains; no dispute raised later can leak in | Training on the answer key, or on disputes that hadn't arrived yet (leakage) |
| **Judge recon frequency by RBI's refund deadline** | The costliest break has a legal clock; running recon daily is what keeps every refund inside T+5 | Running recon weekly to save effort |
| **Choose the alert budget by net ₹, not by precision** | Precision falls as you review more, but each extra fraud stopped is worth far more than a ₹50 review | Reviewing only what the rules raise |
| **Compare rules and model at the same alert budget** | Fraud teams have fixed review capacity; precision at a fixed workload is the fair test | Accuracy, which a "nothing is fraud" model scores 99% on |
| **Realistic normal behaviour** in the simulator: retries, second devices, trips, wrong locations | Without it, any new device or city change *is* fraud, and every metric is inflated | Clean synthetic data |
| **The dashboard reads a 0.6 MB Parquet snapshot** | It deploys anywhere with only Streamlit installed; no database in the cloud | Connecting the dashboard to the warehouse |
| **Dagster assets** with dbt models as assets and **blocking** graded checks | Lineage, schedules and run history; a failed check stops the run before the dashboard updates | Cron + scripts |
| **uv lock file, fixed seed, `ORDER BY` before training** | The same commit always produces the same data, scores and numbers | Unpinned installs, unordered queries |

---

## Realism and calibration

Volumes are scaled down from real Indian payments; rates and rules follow published sources.
Anything that isn't published is marked as an assumption in `config/settings.yaml`.

- **UPI scale:** in November 2026 UPI processed 24.72 billion transactions worth ₹31.13 lakh crore,
  about ₹1,259 per payment ([Business Today, from NPCI data](https://www.businesstoday.in/latest/trends/photo/upi-in-november-about-9500-payments-every-second-and-a-record-824-million-a-day-570538-2026-12-01)).
  Our average is ₹1,547 (median ₹577): merchant payments here include electronics, which pull the average up.
- **UPI fees:** no MDR on UPI payments to merchants; a proposed 0.4% fee was postponed
  ([Inc42](https://inc42.com/buzz/upi-transactions-fall-2-9-mom-to-24-72-bn-in-november/)). It is one switch in the config.
- **Card fees:** 1.8% MDR plus 18% GST on the fee (an assumption at a typical rate).
- **Bank holidays:** no settlement on Sundays, 2nd and 4th Saturdays, or Maharashtra's bank holidays:
  2 Oct, 20 Oct, 10 Nov, 24 Nov and 25 Dec 2026 ([Keka](https://www.keka.com/compliance/public-holiday/maharashtra)).
- **Failed-but-debited payments:** RBI's turnaround times for failed transactions: a failed UPI
  payment to a merchant must be reversed by T+5 calendar days, or ₹100 a day is owed, credited
  without the customer having to complain
  ([RBI circular, 2019](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=11693)).
- **Fraud analyst cost:** ₹4.4 lakh average salary in India
  ([Payscale, 2026](https://www.payscale.com/research/IN/Job=Fraud_Analyst/Salary/ac071317/Early-Career)),
  plus about 35% overheads, over 2,000 working hours; 10 minutes per alert is an assumption.
- **Assumptions:** refund and chargeback rates by category, retry rates by failure reason,
  festival spike sizes, fraud rates per 10,000 payments, how soon recon sees a bank file and
  refunds a customer, and minutes per alert reviewed.

## Testing

- **133 Python tests** (`make test`): generator, settlement maths, each recon break type, refunds and
  chargebacks, data-quality checks, a full end-to-end dbt build, reconciliation graded against the
  answer key, fraud features that provably ignore the future, model reproducibility, every dashboard
  page run headless, the whole Dagster pipeline, the RBI refund clock recounted in plain Python, and
  the review budget worked out on paper.
- **109 dbt tests**: keys, relationships and accepted values, plus custom tests such as "every bank
  rupee is accounted for", "a refund never exceeds its payment" and "the refund clock adds up".
- **GitHub Actions** lints and tests on every push, then runs the full 90-day pipeline through Dagster.

## Project layout

```
config/settings.yaml        every rate and assumption, commented
src/payments_sim/           simulator, ingestion, fraud model, grading, export, Dagster definitions
sql/checks/                 the 10 data-quality checks run on each bank file
sql/*.sql                   exploration and report queries (run with duckdb)
dbt/models/staging/         one clean view per raw table
dbt/models/intermediate/    banking calendar, expected settlement, fraud features
dbt/models/marts/           fact, dimensions, daily KPIs, recon results and breaks, RBI refund clock, fraud alerts
dbt/seeds/                  fee rate card, bank holidays, city coordinates, recon schedules
dbt/tests/                  custom data tests
dashboard/                  the Streamlit app and its data snapshot
tests/                      pytest suite
.github/workflows/ci.yml    CI
Makefile                    one command per step: make help
```

## Limitations and next steps

- The data is synthetic. Production would read bank files from SFTP or an API, with one rate card per acquiring bank.
- Daily batch only. Real-time fraud scoring would need streaming features at payment time.
- A Dagster sensor could process each bank file the moment it lands, instead of a fixed schedule.
- The fraud model's scores aren't calibrated probabilities, and there is no drift monitoring yet.
- The review-budget analysis assumes a reviewed fraud payment is stopped in full, and prices analyst
  time but not the nuisance of false alarms to genuine customers.
- The simulator has no resolution dates for breaks, so there is no aging report of how long breaks
  stay open; the refund clock measures time to detection instead.
- One currency and one bank; card fees don't vary by card type or merchant agreement.

---

Built by Aniket Singh Chahar.
