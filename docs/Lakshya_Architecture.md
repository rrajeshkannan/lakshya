# Lakshya Production Architecture

**Status:** Authoritative production architecture

**Release:** FINAL / Compromise Programming v1

**As of:** 2026-09-30

This document defines the wider production architecture of Lakshya. `docs/Lakshya_Domain_Model.md` records the bounded-context language and the five cross-context contracts. `docs/Lakshya_Pipeline_Sequence.md` describes execution and persistence boundaries. `docs/Lakshya_HowTo.md` describes practical reviewer operation.

---

# 1. Architectural statement

Lakshya is a **family-specific investment-engineering system**, not a generic optimizer.

Its three bounded systems answer three different questions:

```text
LPS — Lakshya Position System
What capital do we actually have?

LFS — Lakshya Formation System
What investment formation should we have?

LTS — Lakshya Transition System
Given what LPS tells us actually exists, and what LFS says we should have,
how can we move from one to the other?
```

The governing principles are:

> **LPS observes. LFS forms. LTS transitions.**

> **Information should be introduced at the layer that genuinely earns the need for it.**

> **A bounded context exposes what its consumer needs, not everything its producer happens to have.**

> **Compute once. Persist immediately. Reuse forever.**

The architecture separates factual observation, analytical formation, transition planning, human decision, and historical memory. No later layer is allowed to quietly become an earlier layer's optimizer.

---

# 2. Domain map and contracts

```text
                         HUMAN
                           │
                           ▼
                          LPS
                   Lakshya Position System
                       │              │
             Formation Evidence      │ Transition Evidence
                       │              │
                       ▼              ▼
                      LFS ────────► LTS
             Lakshya Formation   Lakshya Transition
                  System              System
```

This is deliberately **not** a serial pipeline.

- LPS is the factual upstream system.
- LFS consumes Formation Evidence from LPS.
- LTS consumes Transition Evidence from LPS and Formation Intent from LFS.
- Human review and execution remain outside the analytical systems.

The five architectural contracts are:

```text
1. Formation Evidence       LPS → LFS
2. Transition Evidence      LPS → LTS
3. Formation Intent         LFS → LTS
4. Transition Proposal      LTS → Human / Staging
5. Promotion / Reconciliation
                            accepted attribution + new evidence → LPS
```

The contracts are deliberately **purpose-built projections**, not giant objects exported from LPS or LFS.

---

# 3. LPS — Lakshya Position System

## 3.1 Native question

> **What capital do we actually have?**

LPS is the authoritative factual home for the family's investment world. It observes; it does not form the target architecture.

It owns:

- authoritative source evidence;
- normalized Transactions;
- historical transaction evidence;
- first-class Positions;
- NAV observations and valuation history;
- Position valuation at an observation date; and
- accepted human-maintained Position → Purpose attribution.

It does not own fund selection, behavioural Fund analysis, formation stages, transition decisions, or transaction execution.

## 3.2 Source boundary

For mutual funds, the family's authoritative account statement / CAS is the evidence boundary for transactions and holdings/history.

Family source policy:

- request the statement comfortably before the earliest family mutual-fund investment;
- include all folios, including zero-balance folios;
- retain original unmodified PDFs;
- enter passwords interactively and never store them;
- treat warnings or ambiguity as stop-and-ask-human conditions;
- perform full-history import for each annual review; and
- review validation before accepting factual holdings.

The operational source provider may change without changing the LPS contract. Parser-specific schemas remain implementation details and must not leak into LFS or LTS.

## 3.3 Core data model

```text
LPS
│
├── Transaction
├── Transaction
├── ...
│
└── Position
    ├── Position Identity
    │   ├── Investor
    │   ├── Folio
    │   ├── ISIN
    │   └── Slice
    ├── Units
    └── valuation observation when applied
        ├── NAV
        ├── NAV observation date
        ├── valuation as-of date
        └── Market Value
```

Established Position identity is:

```text
Investor + Folio + ISIN + Slice
```

The physical holding is `Investor + Folio + ISIN`. The slice is the virtual Purpose-bearing portion of that holding. The opening book is `slice-1`. Historical Transactions establish Position units and history.

There is no Portfolio dimension. There is no second Position-state wrapper and no second Transaction concept merely for normalization convenience.

## 3.4 Purpose mapping

Purpose is human-defined. LPS records the accepted relationship:

```text
one Position → exactly one Purpose
one Purpose  → zero, one, or many Positions
```

LPS derives Purpose capital from Position valuation. It does not infer attribution from fund identity, folio identity, transaction type, or formation intent.

Unmapped Positions remain visible and require human attention. A Purpose with zero Positions is valid.

## 3.5 Temporal and valuation semantics

Two dates remain explicit:

```text
transaction_through_date
valuation_as_of_date
```

They need not be equal.

NAV write semantics are sparse:

- store actual recorded observations;
- do not manufacture holiday/weekend observations; and
- do not interpolate missing calendar days.

NAV read semantics are as-of:

```text
NAV as of X
= latest recorded NAV observation on or before X
```

Statement import and valuation are separate commands. `python -m lps.cas_import.runner` parses the CAS, replaces that investor's transactions, reconstructs unit balances, and keeps Purpose attribution. It does not fetch NAV or write market value. `python -m lps.runner --as-of YYYY-MM-DD` asks `lps.nav_engine` for NAV coverage of the active holdings through that date (mfapi.in, cached under `data/nav/`), asks `lps.valuator` to set market value to units times that NAV, then reconciles `data/lps/transition_manifest.json`.

## 3.6 Formation Evidence — LPS → LFS

LPS exposes a purpose-built Formation Evidence projection:

```text
FormationEvidence
├── funds
│   └── fund identity required by formation
└── nav_histories
    └── ISIN → normalized NAV history
```

The fund universe represented by Positions is automatically available. Separately, the human reviewer may supply:

```text
potential_funds_in_scope
```

for additional funds not represented by Positions.

No separate admissibility gate exists inside LFS. Reviewer-selected potential funds are assumed to have passed the human admissibility decision before entering this contract.

Formation Evidence contains no Position attribution, transaction history, transition information, or Fund Fingerprints.

Book valuation requests NAV for the ISINs of active Positions through `lps.nav_engine`. Reviewer-selected potential funds are not part of that request. `data/lps/funds_in_scope.csv` remains the admission and lock-classification list. It is not the NAV fetch list.

## 3.7 Transition Evidence — LPS → LTS

LPS exposes a purpose-built Transition Evidence projection:

```text
Transition Evidence
├── Positions
│   ├── Investor
│   ├── Folio
│   ├── ISIN
│   ├── Units
│   └── valuation observation
│       ├── NAV
│       ├── observation date
│       └── Market Value
├── Transactions
│   └── relevant historical transaction evidence
├── Position → Purpose attribution
└── transition-relevant Fund metadata
```

Transactions themselves are the acquisition evidence. LTS may derive acquisition lots, holding periods, and FIFO consequences from historical Transactions rather than requiring an invented second acquisition object.

Transition-relevant Fund metadata is consumer-driven. LTS may need mechanically relevant attributes such as asset/category characteristics, lock-in characteristics, or other evidence-backed transition constraints. It does not consume behavioural Fund Fingerprints.

Broader Fund metadata is deliberately subject to dependency review after LTS is implemented.

---

# 4. LFS — Lakshya Formation System

## 4.1 Native question

> **What investment formation should we have?**

LFS owns the complete formation engine:

```text
FUND → TEAM → COMPOSITION → MISSION → FINAL
```

These are stages inside LFS, not separate bounded systems.

## 4.2 FUND

> **What kind of teammate is this fund?**

FUND establishes observed individual-fund behavioural evidence from NAV history. Elevation and Protection are behavioural evidence families, not forecasts.

The Fund Fingerprint is an LFS analytical intermediate. It is not an LPS fact and is not a cross-system contract.

The Fund-level weak-Pareto pruning gate between FUND and TEAM also belongs entirely inside LFS:

```text
LFS
  FUND
    ↓ Fund Fingerprint
  FUND → TEAM gate
    ↓ surviving Funds
  TEAM
```

LPS never needs to know the Fingerprint. LTS never needs to know it.

## 4.3 TEAM

> **What kind of collective do these teammates form?**

TEAM forms deterministic singleton, pair, and trio candidates, maximum size 3. Collective evidence is formed from constituent Fund histories rather than by averaging Fund scores first.

The declared comparator surface is:

```text
28 Elevation + 12 Protection = 40 dimensions
```

TEAM uses exact weak Pareto non-dominance:

```text
Elevation  → UP
Protection → DOWN
```

TEAM is elimination, not ranking. It does not import MISSION semantics merely to reduce its universe.

## 4.4 COMPOSITION

> **Where does capital sit within a collective?**

A Composition is **Team + complete weights**.

Canonical positive-weight grid:

```text
singleton: 100%
pair:       19 allocations at 5% increments
trio:      171 allocations at 5% increments
```

Composition fingerprints are durable reusable evidence containing identity, weights and behavioural evidence including NAV, Elevation and Protection. Expensive evidence is persisted immediately and consumed downstream rather than silently recomputed.

The Completion Index is a deliberately narrow Composition checkpoint mechanism, not a generic artifact store.

## 4.5 MISSION

> **Can this Composition serve this Purpose?**

MISSION is the first stage where Purpose semantics enter the analytical contract.

Supported analytical horizons are:

```text
3Y / 5Y / 7Y / 10Y
```

For a finite Purpose horizon, the longest supported analytical horizon not exceeding that horizon is selected. Examples:

```text
4Y → 3Y    6Y → 5Y    8Y → 7Y
9Y → 7Y   12Y → 10Y  13Y → 10Y
```

For an open Purpose, the analytical horizon is locked to 7Y. It is not a separate Purpose input.

The logical sequence is:

```text
Global Composition frontier
        ↓
Achievability, when a finite target exists
        ↓
Protection-only frontier
        ↓
MISSION survivors
        ↓
Trajectory observation
```

Trajectory is descriptive and does not eliminate a MISSION survivor. Insufficient trajectory history is an explicit insufficient-evidence result, not a silent rejection.

## 4.6 FINAL

> **Among already-qualified MISSION Compositions, which is the strongest practical compromise?**

FINAL is production ordering, not another admission stage.

For selected horizon H:

```text
7 Elevation(H) + 12 native Protection
```

Zero-variance spokes are removed deterministically. Retained spokes are equally weighted and converted to population-relative desirability coordinates in `[0,1]`, with higher always better. The Utopia Point is the best observed value on each retained spoke.

```text
d(i,j) = 1 - x(i,j)
L2(i) = sqrt(sum(d(i,j)^2))
```

The smallest unweighted L2 distance is the production winner. L-infinity remains a worst-spoke diagnostic and participates in a joint `(L2, L∞)` frontier; there is no arbitrary L-infinity kill threshold.

FINAL records:

- Lp winner sweep from 1.00 to 10.00 in 0.25 increments;
- leave-one-spoke sensitivity; and
- 5,000 deterministic population bootstrap resamples by default.

Robustness evidence describes stability; it does not override the primary winner.

The production contract is versioned. Changes to the decision rule, spoke surface, percentile semantics, primary norm, weighting, L-infinity treatment, bootstrap semantics, p sweep, tie-breaking, or winner meaning require deliberate release/version changes with tests and documentation.

## 4.7 TARGET formation

TARGET is not a new optimization stage and is not produced by LFS-Main before human Purpose Staging.

The authoritative annual sequence is:

```text
FINAL
  ↓
Purpose Staging
  ↓
Historical Snapshot
  ↓
TARGET
```

TARGET is the fund-level formation implied by the **committed** Purpose state and selected FINAL Composition decisions:

```text
authoritative committed Purpose state
        ↓
selected FINAL Composition per Purpose
        ↓
Composition fund weights
        ↓
fund-level TARGET architecture
```

The LFS → LTS Formation Intent contract preserves the Purpose-level mapping even when multiple Purposes select the same Composition:

```text
Purpose A → Composition A
Purpose B → Composition A
Purpose C → Composition A
Purpose D → Composition A
Purpose E → Composition A
Purpose F → Composition B
```

LFS does not assign Investor, Folio, Position identity, tax treatment, or transition actions.

---

# 5. LTS — Lakshya Transition System

## 5.1 Native question

> **Given what LPS tells us actually exists, and what LFS says we should have, how can we move from one to the other?**

LTS receives two intentionally different contracts:

```text
LPS → Transition Evidence
LFS → Formation Intent
```

Its work is constrained transition analysis:

```text
factual Positions
      +
formation intent
      ↓
match / retain / change / sequence
      ↓
transition simulation
      ↓
Transition Proposal
```

LTS is not another portfolio optimizer.

## 5.2 Formation Intent — LFS → LTS

The LFS output is intentionally semantic:

```text
Purpose → (committed TARGET capital, selected Composition)
```

It preserves Purpose identity even when multiple Purposes select the same Composition. LFS publishes reviewed allocation and exact reconciled TARGET amounts in `data/lfs/reviewed_capital.json`, bound to the committed working revision, as-of, factual Position file, intent file and FINAL summary. LTS validates that contract before allocating; the sum of TARGET capital equals economic CURRENT plus explicitly committed additional capital. LTS preserves physical supply and creates a separate amount-based prospective investment plan for new money, using the same formation gaps after retained holdings and 50:50 Investor funding. The plan does not establish units or factual folios. LTS also projects the committed monthly_plan onto the frozen FINAL weights, independent of temporary cascade adjustments, using the same prospective destination policy and equal Investor funding. This recurring plan is separate from immediate TARGET capital and establishes neither actual units nor SIP mandates. CURRENT attribution is never changed by publishing intent. `purpose.csv` remains intent-only and the existing FINAL summary remains the selection authority. The explicit legacy replay path is described in the HowTo.

It does **not** contain Position IDs, Investor/Folio assignments, tax treatment, or transaction instructions.

## 5.3 Transition Proposal — LTS → Human / Staging

LTS produces:

> **a proposed transformation of Positions and Purpose-attributions.**

More fully:

> **LTS produces a proposed transformation of Positions and Purpose-attributions, suitable for human review, execution, and subsequent promotion into the LPS mapping after the resulting Positions are observed.**

One or more candidate simulations may coexist. A proposal is non-authoritative and must not mutate LPS factual Positions or accepted attribution.

A proposed Position can temporarily use:

```text
Investor + existing Folio + ISIN
```

or:

```text
Investor + NEW-FOLIO-001 + ISIN
```

where `NEW-FOLIO-001` is a simulation-local placeholder and never a real-world folio identity. A proposal-local Position ID may also distinguish separate intended allocations before a real folio exists.

The design does not introduce a generic `Action` abstraction merely for implementation convenience. A new domain concept must earn its existence through demonstrated need.

## 5.4 Transition constraints

Where genuinely evidenced by source material, LTS may reason about:

- ELSS lock-in;
- acquisition-date tax consequences;
- STCG/LTCG implications;
- exit loads;
- transaction costs;
- liquidity;
- minimum transaction constraints;
- SIP/STP/SWP sequencing; and
- retain/exit/stage/switch/redeem/invest alternatives.

Transactions already retained by LPS are the evidence from which acquisition chronology may be derived. If a source gap prevents a conclusion, the fact remains unknown.

## 5.5 Human execution boundary

LTS proposes. The human executes.

LTS must not:

- reopen FUND admission;
- redefine TEAM formation;
- alter Composition weights because of existing holdings;
- rerun MISSION merely because transition is inconvenient;
- replace a FINAL winner with a newly optimized fund;
- encode hidden Purpose priorities;
- invent tax/cost/transaction facts; or
- execute transactions automatically.

---

# 6. Reconciliation and Promotion

After a selected LTS proposal is effected by the human, new authoritative source evidence is imported into LPS.

LPS reconstructs the resulting factual Positions from that evidence.

The reconciliation workflow then:

1. detects factual changes and candidate matches to the staged proposal;
2. identifies newly observed Positions, including real folios corresponding to proposal-local NEW markers;
3. presents proposed Purpose attribution to the reviewer; and
4. records the reviewer's accepted Purpose attribution in LPS.

The governing rule is:

> **LTS proposes. External evidence establishes Positions. Human acceptance establishes Purpose attribution. LPS records the resulting factual state.**

This asymmetry is intentional:

```text
Position proposal
    ↓
human execution
    ↓
external evidence
    ↓
LPS establishes resulting Position
```

and:

```text
Purpose-attribution proposal
    ↓
human acceptance
    ↓
promotion
    ↓
LPS accepted Purpose attribution
```

Promotion does not manufacture a Position. It reconciles a proposal against subsequently observed evidence.

---

# 7. Post-FINAL review and annual persistence

The post-FINAL boundary is deliberately human-controlled and non-optimizing.

```text
FINAL
  ↓
PURPOSE STAGING
  ↓
HISTORICAL SNAPSHOT
```

## 7.1 Purpose Staging

Purpose Staging is a deliberately small human-in-the-loop reconciliation workspace. It does not alter FUND, TEAM, COMPOSITION, MISSION, FINAL, or selected FINAL Composition.

The human controls the meaningful staging levers: `value`, `monthly_plan`, `capital_acquire_pct`, and `sip_acquire_pct`. A finite `due` remains fixed context; an open due uses the fixed 7Y analytical horizon. `analytical_horizon_years` is therefore not a human Purpose field.

The accounting contract is:

```text
Purpose reduction → common pool
pool acquisition  → another Purpose
```

Acquisition percentages use the same pool base at the start of the acquisition phase for that turn; they are not applied sequentially to a shrinking pool.

The reviewer cannot silently create capital or SIP by increasing a capital value or monthly plan. Changes to desired or due are upstream Purpose-input changes, not staging levers, and do not manufacture cash release.

The authoritative `data/lfs/purpose.csv` remains unchanged until explicit COMMIT. COMMIT requires reviewer satisfaction and both pools equal to zero; the authoritative file is backed up before promotion.

## 7.2 Historical Snapshot

Historical Snapshot is a human-controlled Git persistence boundary. It is memory, not a transaction ledger.

The durable record includes appropriate reviewed material under:

```text
data/lps/
data/lfs/
data/lts/
data/nav/
```

Generated runtime output and forensic logs remain disposable/Git-ignored where configured.

---

# 8. Shared event vocabulary

Lakshya uses a shared factual event vocabulary across observation and transition planning. LPS records events that actually appear in authoritative evidence; LTS may reason about planned events until they become observed evidence.

```text
Purchase
Systematic Investment
Redemption
Switch In
Switch Out
Systematic Investment Rejection
STP-related
SWP-related
Stamp Duty
STT Paid
```

This gives observation and planning a common language without requiring LPS to know future events or LTS to own source parsing.

---

# 9. Production invariants

1. **LPS observes. LFS forms. LTS transitions.**
2. Observed is not inferred.
3. Unknown is not zero.
4. A Purpose horizon is not a demand for equivalent lived Fund history.
5. A calculation does not automatically become a downstream input.
6. Persisted evidence is reused rather than silently recomputed.
7. A higher stage consumes only information whose semantic need it has earned.
8. Experimental exploration may discover a rule; production codifies the rule explicitly.
9. A production rule changes only through deliberate versioned release.
10. Rich evidence may be compressed for a higher-order boundary, but compression must not erase meaning.
11. A later-stage failure does not invalidate valid upstream evidence.
12. Family-level observation does not retroactively change an upstream winner.
13. Human Purpose priority is expressed through review inputs, not hidden system ranking.
14. Historical persistence records reviewed state; it is not an automatic transaction ledger.
15. Economic state is source-derived and must never be inferred from analytical outputs.
16. Transition planning must not become a second portfolio optimizer.
17. A proposed Position is not an established Position.
18. A proposal-local NEW folio marker is never a factual folio.
19. External evidence establishes Position facts.
20. Human acceptance establishes Purpose attribution.
21. Fund Fingerprints belong entirely inside LFS.
22. Domain concepts are not invented for implementation convenience.

Preferred lifecycle:

```text
compute → persist → validate → consume
```

---

# 10. What the architecture deliberately rejects

Without an earned domain need, Lakshya does not introduce:

- Portfolio as a separate dimension;
- a wrapper around Positions representing a second state model;
- a second Transaction concept;
- Fund Fingerprints outside LFS;
- automatic Purpose inference or trimming;
- hidden Purpose priority rankings;
- transition-time re-optimization of formation;
- fabricated folio identities;
- invented tax/cost facts;
- automatic transaction execution; or
- a generic Action abstraction merely because transition code needs verbs.

This is deliberate conservatism, not missing functionality.

---

# 11. Parking / deliberately deferred questions

The architecture deliberately parks the following until evidence earns them:

- formal LPS contract versioning beyond the current release discipline;
- Fund metadata minimization after LTS dependency archaeology;
- benchmark evidence as an analytical lens;
- legacy Fund evidence/ratio/downside machinery not yet proven necessary;
- broader Fund scheme attributes in LPS;
- NAV source/evidence evolution beyond the established architecture;
- unusual transaction/identity edge cases;
- richer Purpose mapping;
- Purpose residual/over-target automation;
- unmapped-Position automation;
- a formal Z-trigger framework for rare exceptions;
- broader LPS reference-data expansion;
- Purpose-specific external views until a consumer earns one.

Family Architecture Validation is not a pipeline stage. Purpose Staging is `python/lfs/purpose_staging/`, started with `python -m lfs.review_runner`. Production runs MISSION, then FINAL. Purpose Staging is the separate human review after that, and LTS reads the committed result.

Parking means deliberately refusing to make architecture pay for a need before evidence demonstrates it.

---

# 12. Engineering consequence

The contracts are the primary architectural fulcrum.

When a new requirement appears, the first question is:

> **Which bounded context genuinely owns this knowledge, and which contract earns the need for it?**

The second question is:

> **Is this a fact, an analytical intermediate, an intent, a proposal, or an accepted promoted fact?**

Implementation must express the domain model rather than silently redefine it.

The complete domain map, contract definitions, ubiquitous language, and invariants are maintained in `docs/Lakshya_Domain_Model.md`.

---

# Appendix — Current Implementation Status and Transition Boundary

**Status date:** 2026-10-01  
**Release:** Production v1.0.0, valuation as-of 2026-09-30. See `docs/Lakshya_Current_Status.md`.  
**Purpose of this appendix:** Enrich the established architecture with the current implementation evidence without replacing or weakening any previously documented contract.

The established architecture remains authoritative. This appendix records the current implementation evidence. It does not redefine the domain model, introduce a second optimizer, or convert a review artifact into execution authority.

## Current boundary

Lakshya continues to separate three responsibilities:

```text
LPS — factual Economic CURRENT
LFS — reviewed formation intent and TARGET inputs
LTS — constrained CURRENT → TARGET analysis
```

The transition foundation currently works from source-derived transaction and position evidence, explicit Purpose attribution, and reviewed formation intent. The human review and external-execution boundary remains intact.

## Implemented transition foundation

The current implementation includes:

- a source-derived Position and acquisition-lot bridge;
- availability and lock-in classification;
- explicit Position → Purpose transition mapping;
- reconciliation reporting at lot, Position, Purpose, and transition levels;
- explicit locked-holding representation;
- selected-fund evidence; and
- slice materialization written by the LTS runner into `data/lts/materialized_transition_slices.csv`.

## Validated evidence

The current validation evidence, from the 2026-09-30 valuation, includes:

- **696 lots** and **34** active slices (53 position rows);
- **604 available** lots and **92 locked** lots, all ELSS and all `RETAIN`;
- no negative lot balances in the validated result;
- position market value **₹14,790,485.6443662**, matching the materialized slices on units and market value;
- **68** slices and **49** pending orders in `MAN-2026-09-30-01`, agreeing with the execution playbook; and
- `pytest python/tests/` passed 408 tests.

The artifacts are a human review plan, not permission to execute transactions.

## Design invariants retained

The implementation must continue to preserve the following:

1. Position identity is `Investor + Folio + ISIN + Slice`. The physical holding remains `Investor + Folio + ISIN`.
2. Ownership and Purpose attribution remain explicit.
3. `transaction_through_date` and `valuation_as_of_date` remain separate.
4. Source facts and analytical interpretation remain distinguishable.
5. Locked holdings are explicit and are not silently treated as available.
6. Unknown facts remain unknown.
7. Materialization is a review artifact, not execution permission.
8. LTS is constrained transition analysis, not a second portfolio optimizer.
9. Source anomalies are classified rather than silently deduplicated or discarded.

## Closed gaps

The 2026-09-26 clean run, with LPS, LFS, and LTS sharing as-of **2026-09-06**, closed the previously open implementation gaps. The figures in this list are that close. The live book is the 2026-09-30 valuation above.

1. Materialization is wired into `python -m lts.runner`. The runner writes `data/lts/materialized_transition_slices.csv` together with the mappings, purpose reports, availability files, and `manifest.json`.
2. Every FINAL-selected fund is funded at its Composition weight. `RETAIN` is the same-Purpose, same-ISIN overlap. A selected fund that the Purpose does not already hold is an `INVEST`, not a missing retain.
3. Position market value, the LFS position snapshot, availability, purpose reports, mappings, slices, and the manifest agree at **₹15,233,131.3171967**. The earlier ₹27,420.24 gap was a NAV-date split: positions had been priced at the 8 Sep print while availability used the 6 Sep as-of print (4 Sep). One shared as-of removes it.
4. The same-day Parag Parikh rows on folio `11002746` / `INF879O01027` are two real purchases. Their running balances step up by the purchased units, and the bank debits match. They are not copies to delete. A repeated zero-unit IFSC note does not change units. Same date, amount, and description are not enough to call two rows duplicates when the running balance differs. Do not silently drop rows.
5. The clean run reproduced the artifact set: 34 active positions, 696 lots (602 available, 94 locked), 46 mappings, 46 slices, and six balanced Purpose reports.

LTS artifacts remain a human review plan. They do not execute transactions and they do not mutate LPS.


## Architectural interpretation of the current implementation

The current implementation should be read as an incremental realization of the existing contracts:

- LPS remains the factual source of Positions, Transactions, valuation observations, and accepted Purpose attribution.
- LFS remains responsible for reviewed formation intent and TARGET inputs.
- LTS consumes those projections to classify and analyse feasible transitions.
- Materialized slices and reconciliation reports are evidence artifacts within the transition workflow.
- No diagnostic discrepancy is to be hidden by changing an upstream domain contract.

Those closed gaps do not justify moving tax assumptions, source interpretation, or transaction execution into LPS, LFS, or LTS without an explicitly earned contract.

### Explicit retained attribution acceptance

A human-approved, source-bound LTS proposal may establish revised Purpose-bearing Slices for fully retained physical holdings through LPS. The physical identity, units, NAV, market value and historical Transactions are conserved. No transaction is inferred. Pending physical redemptions defer promotion of the affected holding. A durable private before/after record provides acceptance provenance and retry safety; ordinary observation must later preserve this accepted state.

### Routine observation after accepted attribution

CAS evidence establishes physical holding totals, never virtual Purpose associations. Full-history import preserves unchanged accepted shared Slices using unit-bearing transaction evidence; an ambiguous change stops before factual file replacement. A new observed holding remains unassigned until human acceptance. Complete liquidation zeroes the accepted slices. The capital projection preserves the latest accepted multi-Slice allocation. Changed shared holdings require reconciliation; historical Purpose attribution is not a requirement.

### Purpose-capital projection for annual review

LPS validates the latest accepted Position book against current transaction totals and valuation at T, then aggregates existing market value by Purpose. LFS consumes the capital projection in memory and records its exact amounts and source provenance in the existing manifest. MISSION and trajectory preparation use a shared deterministic input digest; no separate Position or Purpose-capital CSV is needed. The analytical date determines NAV statistics and Purpose horizon; it is not an attribution-effective date. No historical unit reconstruction or attribution replay. LTS receives the full current Position book directly from LPS and formation intent directly from LFS.

### Evidence-backed physical settlement

Each LTS order is one economic intention with 0..many redemption Transactions and 0..many purchase Transactions, linked by the same order_id in the playbook, manifest and human mapping. CAS establishes units; no redemption units are credited to a different Fund. A single unambiguous source order can accumulate partial redemptions; multiple competing source orders require explicit linkage except for a single full-group redemption. Actual purchase tranches may interleave with redemptions. The human mapping links actual purchase evidence to the existing target Purpose, without repeating intention. PENDING, PARTIAL, FULFILLED and explicit SETTLED/CLOSE states separate physical progress from human completion. Report cumulative recorded amounts and differences; do not infer net cash or deductions. Human acceptance/promotion of resulting attributed Slices remains separate. Evidence is revalidated on replay, and physical units are never mutated by reconciliation.

### Observed attribution acceptance

After CAS establishes physical units and settlement validates order lineage, LPS may accept the intended Purpose automatically for a fully explained unassigned dedicated holding. It never overwrites accepted attribution from an old order. Shared-holding ambiguity during CAS import and mixed/unassigned/residual observations use a human full-holding allocation bound to exact unit-bearing evidence and previous attribution. Validation conserves physical units and current value; the review is local, and accepted before/after books are privately archived for the post-observation path. Purpose closure remains a human decision; physical consumption is observed, surviving capital is explicitly reallocated, and old history is preserved.

### Purchase constraint preflight

Scheme/plan purchase rules are dated, source-reviewed LPS metadata keyed by ISIN and transaction kind. LTS consumes those facts to check prospective lump sums, SIP installments and estimated reinvestment proceeds; the rule hash and per-line checks live in the existing LTS manifest. Unknown or invalid constraints produce review alerts, not implicit approval. Actual execution-day checks use the real amount and applicable initial/additional/SIP context. No change to selected Compositions, economic budgets, proposed units or factual Positions. Amount alternatives and residuals are advisory, with any redistribution remaining human-controlled.
