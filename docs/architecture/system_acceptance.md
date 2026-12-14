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
