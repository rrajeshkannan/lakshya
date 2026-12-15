# Annual operational runbook

This is the concise operating checklist after system acceptance SYS-01–23.
The detailed commands and business decisions remain in [HowTo](Lakshya_HowTo.md).
Use one operator, private local backups, and a single current observation
boundary T. Never use the synthetic acceptance data as family records.

## 1. Prepare the annual boundary

- Record the intended as-of date, repository revision, Python environment
  and operator-approved Fund scope. Use `python -m pytest -q` before a
  significant release; do not confuse synthetic CI with a family run.
- Privately preserve the previous durable annual outcomes (LFS/LTS
  manifests and summary, committed funding, tax preflight, factual
  Position/Transaction files, accepted attribution, order lineage and
  settlement mapping). Confirm backups can be read. Keep credentials
  and CAS files outside public version control. Archiving the completed
  transient workspace is optional if the human wants additional history.
- Resolve or explicitly retire old transition orders; archive manifest
  and mapping before replacement. Do not erase outstanding evidence.
- Before the first CAS import of a fresh annual sequence, clear the
  completed `output/` workspace (including hidden runtime files), after
  preserving any unfinished human inputs or optional history you want.
  Never clear it between runners, during an unfinished review, or when
  resuming interrupted computation. Do not relabel old analytical evidence.

## 2. Establish factual CURRENT

```bash
python -m lps.cas_import.runner input/<CAS.pdf> --investor <Investor> --as-of "$AS_OF"
python -m lps.runner --as-of "$AS_OF"
```

Set AS_OF to the chosen ISO date first. Repeat CAS import for each investor
using complete history; use the review options in HowTo section 11D only
when attribution requires human resolution. Review units, balances,
valuation, order progress and unresolved attribution before proceeding.
Confirm that all active Purposes are declared and no later unit events
are present. Do not manually edit the factual book.

CAS publishes the two files individually atomically, not as a pair. If
publication fails, stop all runners. Restore **both** files from the
same coherent private pre-import backup, replay the complete CAS
observation, then reprice and reconcile. Never scale mismatched units
or bypass an LTS/LFS/LPS consistency error.

## 3. Formation and review

```bash
python -m lfs.runner --as-of "$AS_OF" --workers 2
python -m lfs.review_runner init --as-of "$AS_OF"
```

The worker count is an example, not a universal optimum. Check disk
space and the actual candidate population. Review the whole-family
FINAL publication and Purpose summaries before initializing staging.
Partial research runs do not authorize a family review. Keep evidence
unchanged during human review. Use review turns and inspect consequences,
both common pools, and total resources before commit. Only the human
chooses capital and SIP priorities.

```bash
python -m lfs.review_runner review --as-of "$AS_OF"
python -m lfs.review_runner commit --as-of "$AS_OF"
```

A zero pool is necessary, not sufficient, for human approval. Verify
the COMMITTED reviewed-capital artifact and the frozen FINAL.

## 4. Transition and execution

```bash
python -m lts.runner --as-of "$AS_OF"
```

Inspect retained/locked slices, all orders, tax estimate, additional
investment and monthly SIP plans, and dated purchase constraints.
These are proposals, not executed trades. Confirm scheme requirements
and actual amounts with available sources. Only after explicit approval,
accept fully retained attribution using the reviewed LTS manifest digest
(HowTo 11B.1). Execute externally, import complete CAS observations,
map actual redemption/purchase evidence and close orders explicitly.
Accept any genuinely ambiguous attribution through the LPS review
mechanism. Keep actual amounts distinct from planning figures.

## 5. Recovery and completion

| Condition | Action |
|---|---|
| Same-input interrupted Composition computation | Full LFS rerun; inspect reused and newly computed work counts |
| FINAL missing, valid MISSION | LFS with `--resume-from mission` and same T |
| MISSION missing/stale, valid GLOBAL and unchanged analytical inputs | LFS with `--resume-from global` and same T |
| Changed T, Fund scope or historical NAV | Discard completed transient workspace (optional private copy); fresh full LFS |
| Stale or changed review sources | Stop; re-establish current LPS and whole-family LFS; archive and reinitialize review |
| Inconsistent physical book | Stop; recover coherent factual files and replay source evidence |
| Unresolved old transition | Review and preserve history before deliberate replacement |

Do not manufacture checkpoint files or edit provenance hashes. Retain
private evidence of the completed annual exercise. Close a Purpose only
after actual consumption and human-approved redistribution of residual
capital and freed monthly commitments; verify no remaining active
allocation before removing it from intent. A changed Purpose declaration
requires fresh MISSION/FINAL and a new authorized review for another plan.

## 6. Performance and stopping rule

Use the optional synthetic benchmark described in
[system acceptance](architecture/system_acceptance.md) for a repeatable
engineering baseline. On the actual private annual run, record hardware,
workers, admitted Funds, TEAM and Composition counts, stage elapsed times,
output disk footprint and peak memory with local monitoring. Do not share
private portfolio data or output in public CI. Compare like-for-like
inputs and worker counts; investigate only a material time, storage or
memory problem. No target runtime is promised by the small synthetic
benchmark.

System acceptance establishes representative scenario coverage, not
fault-free operation under arbitrary crashes, actual PDF parsing,
current tax-law correctness or full-size family performance. CAS
pair-wide automatic recovery and cryptographic inventory of every
intermediate artifact remain explicit limitations. Keep the operational
backup discipline. Reopen engineering work when an actual consequential
finding justifies it; do not pursue a zero-debt target.
