# System acceptance — representative synthetic lifecycle

This is a validation-only increment after PR #21. The goal is to discover
consequential operational problems, not create another general refactor.

The suite copies only the four Python source packages into a temporary
workspace. No real family data, input files, credentials or outputs are
copied. Real CLI processes consume the production filesystem layout; NAV
observations and normalized CAS Transactions are synthetic external inputs.
No real trades or network retrieval are required. Actual PDF parser/AMC
connectivity is outside this system scenario.

| Case | Expected result |
|---|---|
| SYS-01 initial observation | Two investors, two holdings; CAS persistence establishes units; human allocates unassigned holdings |
| SYS-02 actual formation | X dominates Y across the applicable FUND surface; run TEAM, COMPOSITION, GLOBAL, MISSION and FINAL; whole-family publication, no post-T NAV |
| SYS-03 annual review | Release capital and SIP, reject unbalanced commit, acquire with additional funding, frozen FINAL, committed intent |
| SYS-04 transition | Actual lot-lock path, three purchase paths and rule checks, four outputs, matching order IDs, exact budget and investor split; no factual writes |
| SYS-05 execution | Retained re-slicing accepted; two tranches each leg, explicit order lineage, monetary difference, human CLOSE, actual new Purpose positions, no replay |
| SYS-06 bonus | Separate actual lump-sum observation, not redemption funding; review any unassigned target; exact final factual capital (less recorded difference) |
| SYS-07 recovery | Delete a FINAL output, resume from MISSION; delete MISSION output, reject invalid resume then recover from GLOBAL; compare actual outputs and fingerprint bytes |
| SYS-08 stale handoff | Changed Purpose intent and partial FINAL publication cannot authorize annual family review |

Run with:

```bash
python -m pytest -q python/tests/system/test_annual_lifecycle.py
```

The first scenario deliberately has a known singleton analytical winner:
it tests the real scientific chain without depending on a particular
compromise rank in a complex synthetic population. It is not a realistic
market simulation or a proof of actual family financial correctness.
Follow-up only where justified: comparative multi-Fund populations and
parallel equivalence, fault injection during expensive stages and factual
pair publication, locked lots/shared holding ambiguity, next annual
boundary and closure. Existing component tests retain their purpose.
Measure before optimizing. Any failing acceptance case is a finding;
do not change expected financial results merely to obtain a green CI.


## Comparative formation and interrupted work (second increment)

| Case | Expected result |
|---|---|
| SYS-09 comparative scientific progression | Real NAV histories with contrasting frequent moderate vs rare deep adversity; two FUND survivors, multi-Fund candidates, multiple GLOBAL survivors, comparative FINAL; independently check L2/Linf scores and historical cutoff |
| SYS-10 parallel equivalence | Clean one-worker and two-worker executions publish byte-identical scientific CSVs, full and compact fingerprints, and FINAL archive |
| SYS-11 interrupted Composition work | Inject failure after two complete durable fingerprints; add truncated unpublished fingerprint; full restart reuses two unchanged work units and computes only missing work, reproduces clean baseline |
| SYS-12 changed input boundary | A valid historical NAV correction before T blocks reuse and leaves existing scientific outputs unchanged |

Use `python -m pytest -q python/tests/system/test_comparative_recovery.py`.
The interruption is deterministic parent-process exception injection, not a
hard OS crash or storage/power failure; no scientific computation is mocked.
A single worker uses the same process-pool implementation as two workers.
The comparison excludes runtime logs, elapsed time, manifest run IDs and
filesystem metadata indices; it includes actual analytical output bytes.
The small population and 20 bootstrap resamples are for acceptance
correctness, not representative performance benchmarking. Future NAV
observations are deliberately extreme to exercise the historical cutoff.
No production code or real portfolio data is changed. Factual-pair
publication faults, locked lots/shared attribution, larger performance
measurements and second annual cycle remain separate acceptance objectives.


## Factual safety and restrictions (third increment)

| Case | Expected result |
|---|---|
| SYS-13 equity holding | Old FIFO lot partially sold; 60 recently acquired units remain restricted under Lakshya's existing 365-day policy, only 40 of unwanted Fund redeemed |
| SYS-14 ELSS holding | Same physical total but 60 units acquired less than three years ago; only 40 redeemed |
| SYS-15 shared folio | Unchanged CAS preserves 70/30 attribution; new 10 units block publication until human review; wrong total and stale token rejected with both files unchanged |
| SYS-16 partial factual publication | Inject error between the two CAS file replacements; detect inconsistent book in LPS, LFS and CAS retry; restore both files from known private backup and replay normalized history |
| SYS-17 stale Transition safety | Same interrupted publication after committed review must prevent LTS from issuing proposals based on mismatched factual sources |
| SYS-18 later physical events | Offsetting post-boundary purchase/redemption cannot authorize planning even when net balances match |

Run `python -m pytest -q python/tests/system/test_factual_safety.py`.

These tests distinguish a restricted lot from all units of a Fund. The
equity restriction is Lakshya's chosen policy, not a legal prohibition.
The test does not verify actual tax law or execute trades. The injected
CAS failure is a controlled second-replacement exception, not an OS crash.
Current CAS publication is not pair-atomic; manual coherent backup recovery
is an explicit existing operational requirement, not an automatic recovery
claim. The initial CI run (49359901118: 548 passed, 1 failed) confirmed
SYS-17: LTS returned success and published proposals from an inconsistent
book. The targeted correction validates exact per-holding physical totals
using the canonical LPS primitive and rejects later unit events before
allocation, with the same loaded ledger used for lot calculation. SYS-18
covers offsetting later events. No scientific or allocation rule changes,
no real family data changes. This does not implement automatic CAS
pair-wide recovery or a new review provenance contract.


## Continuity across annual boundaries (fourth increment)

| Case | Expected result |
|---|---|
| SYS-19 completed first-year transition | Real first-year Formation, committed review, 100 unwanted units redeemed and reinvested; all orders closed and observed attribution established |
| SYS-20 new annual boundary | Append new NAVs without revising history, consume 60 Education units at observed NAV; CURRENT corpus 16,800 rather than prior planned 20,000; old analytical workspace/review rejected |
| SYS-21 human-controlled closure | Reject premature Purpose removal while residual remains; human marks goal complete, releases 4,800 residual corpus and 100 monthly SIP through staging, Retirement receives both |
| SYS-22 annual order continuity | Existing settled order history protects previous proposal; explicitly archive before new empty redemption plan; accept retained re-attribution without ledger mutation |
| SYS-23 closed Purpose publication | Remove Education only after attribution reaches zero and SIP is released; rerun from GLOBAL, current FINAL covers only Retirement, old archived evidence remains unchanged, old review cannot authorize another proposal |

Run `python -m pytest -q python/tests/system/test_annual_continuity.py`.
This scenario intentionally uses whole units, known synthetic NAVs, and
one known analytical winner to make the economic oracle independent of
floating-point allocation. It exercises human-directed closure of a goal,
not automation of goal completion, and explicit private archival rather
than a new archival service. No production source or real data is changed.
The scenario does not attempt further execution after closure in the same
annual review workspace; any subsequent proposal needs a new authorized
review, not the previous committed one.


## Operational readiness and measured performance (fifth increment)

PR #25 pre-merge CI: 551 tests passed (run 49362680264). SYS-01–23
are exercised by the synthetic system suite, including the FACT-001
production correction. This is not an actual family annual run.

An opt-in benchmark uses two synthetic Funds with dense weekday NAVs,
two Purposes and the real LFS runner. It measures one-worker cold,
two-worker cold, same-input full restart and resume from MISSION. Each
mode must reproduce the scientific artifacts byte for byte, and the
warm full run must compute zero new fingerprints. Uses 5,000 bootstrap
resamples by default. No machine-dependent timing thresholds.

```bash
python -m pip install -e ".[test]" psutil
python python/tests/system/benchmark_lfs.py --report /tmp/lfs-benchmark.json
```

The standalone GitHub Actions workflow is manually runnable and
automatically runs on benchmark changes only. Its JSON report includes
environment, actual candidate and survivor counts, elapsed time, measured
stage timings, sampled peak process-tree RSS and file sizes. RSS sums can
double-count shared pages; these are sampled peaks, not precise unique
physical memory consumption. One trial is a baseline, not a statistically
robust speedup claim. Small two-Fund workload cannot establish full-family
runtime or maximum memory needs; do not extrapolate linearly to thousands
of Compositions. No production dependency on psutil or benchmark code.

See [annual operational checklist](../Lakshya_Annual_Runbook.md).
Optimize only after a real measured bottleneck warrants the work.


## Completed-workspace disposability (SYS-24)

The operational cleanup boundary is before the first CAS import of a
fresh annual sequence, not before each runner. The same transient
workspace remains available throughout LPS, LFS, Purpose Staging and LTS,
including any same-input recovery or unfinished review.

The annual continuity test now runs twice: the previous archival/recovery
case still tests rejection of changed analytical inputs, and the normal
clean-start case deletes the whole completed `output/` tree, including
hidden runtime files, before the next year's CAS observation. No previous
output is copied or restored in the clean-start case. It verifies that all
durable file hashes survive cleanup; the previous committed funding,
FINAL summary, tax estimate, order lineage and accepted attribution
remain available, and the second annual cycle and explicit closure
complete from persisted factual history. Prior durable annual outcomes
are privately archived before replacement, not regenerated from output.

Run `python -m pytest -q python/tests/system/test_annual_continuity.py`.
This is a test of operational disposability, not a claim that every
historically useful analytical or human-review metric is already included
in the durable record. The selected Achievability fields and separation
of runtime versus publication manifests are separate design decisions.
The existing tax preflight report remains durable for financial planning.
No production files, artifact contracts or real portfolio data change.
