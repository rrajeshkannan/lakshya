# Lakshya Domain Model

**Status:** Authoritative domain model

**As of:** 2026-09-30

This document records the bounded-context boundaries, ubiquitous language, ownership rules, and cross-context contracts established during the Lakshya architecture elicitation. It is complementary to `docs/Lakshya_Architecture.md`: this document defines the domain boundaries; the Architecture document describes the wider production architecture and analytical stages.

---

# 1. Domain map

Lakshya has three bounded contexts.

```text
                         HUMAN
                           │
                           ▼
                          LPS
                   Lakshya Position System
                   "What capital do we actually have?"
                       │              │
                       │              │
                       ▼              ▼
                      LFS            LTS
             Lakshya Formation   Lakshya Transition
                  System              System
          "What formation should   "How do we move from
               we have?"             one to the other?"
                       │              ▲
                       └──────────────┘
```

The flow is deliberately not a serial pipeline. LPS is the factual upstream system. LFS consumes LPS formation evidence. LTS consumes both LPS transition evidence and LFS formation intent.

The governing principles are:

> **LPS observes. LFS forms. LTS transitions.**

> **Information is introduced at the layer that genuinely earns the need for it.**

> **A bounded context exposes what its consumer needs, not everything its producer happens to have.**

---

# 2. Bounded contexts

## 2.1 LPS — Lakshya Position System

**Native question:**

> **What capital do we actually have?**

LPS is the authoritative factual home for the family's investment world.

LPS owns:

- authoritative source evidence;
- normalized Transactions;
- historical transaction evidence;
- first-class Positions;
- NAV observations and valuation history;
- Position valuation at an observation date; and
- human-maintained Position → Purpose attribution.

LPS does not own:

- fund selection;
- behavioural Fund analysis;
- TEAM, COMPOSITION, MISSION, FINAL, or TARGET formation;
- transition decisions; or
- transaction execution.

Statement parsing, NAV history, and Position valuation stay inside LPS and stay separate from each other. A statement import establishes Transactions and unit balances. Valuation applies a stored NAV observation later, at `valuation_as_of_date`. Market value is units times that NAV.

### Position identity

An established Position is identified by:

```text
Investor + Folio + ISIN + Slice
```

The physical holding is `Investor + Folio + ISIN`. The slice is the virtual portion that carries one Purpose. The opening book is `slice-1`. A Position has exactly one Purpose attribution once accepted into LPS.

A Purpose may have zero, one, or many Positions.

Therefore:

```text
Purpose with zero Positions  → valid
Position with zero Purpose   → not valid as an accepted LPS attribution
```

### Purpose

Purpose is a family domain concept. The family defines its identity and desired state. LPS records the accepted relationship between a Position and a Purpose and can derive Purpose capital from Position valuations.

LPS does not infer Purpose attribution from fund identity, folio identity, transaction type, or target formation.

---

## 2.2 LFS — Lakshya Formation System

**Native question:**

> **What investment formation should we have?**

LFS is the analytical formation bounded context.

Its analytical production stages are:

```text
FUND → TEAM → COMPOSITION → MISSION → FINAL
```

TARGET is deliberately derived only after the reviewed Purpose state has passed Purpose Staging and the annual persistence boundary:

```text
FINAL → Purpose Staging → Historical Snapshot → TARGET
```

These are stages inside LFS, not separate bounded contexts.

LFS owns:

- behavioural Fund evidence;
- Fund Fingerprints;
- Fund-level pruning between FUND and TEAM;
- TEAM formation;
- COMPOSITION formation and fingerprints;
- MISSION suitability analysis;
- FINAL compromise selection; and
- TARGET formation implied by the committed Purpose state and selected FINAL Compositions.

LFS does not own:

- CAS/source parsing;
- actual family Positions;
- transaction history as a factual source;
- tax/transition mechanics;
- folio creation;
- transaction execution; or
- Position-level transition instructions.

Fund Fingerprint is an LFS analytical intermediate. It is not an LPS fact and is not a cross-context contract.

---

## 2.3 LTS — Lakshya Transition System

**Native question:**

> **Given what LPS tells us actually exists, and what LFS says we should have, how can we move from one to the other?**

LTS is the constrained transition bounded context.

LTS owns:

- comparison of factual Positions against formation intent;
- transition feasibility analysis;
- transition simulations;
- sequencing analysis;
- transition proposals; and
- reconciliation support for proposals after execution.

LTS does not own:

- TARGET selection;
- a second portfolio optimizer;
- factual Position state;
- Purpose policy;
- source parsing;
- automatic transaction execution; or
- authority to manufacture missing transaction, tax, cost, or folio facts.

Where genuinely evidenced, LTS may reason about constraints such as lock-ins, acquisition-date tax consequences, exit loads, transaction costs, liquidity, minimum transaction constraints, and SIP/STP/SWP sequencing. Each such constraint must be earned by source evidence.

---

# 3. The five cross-context contracts

These contracts are the primary architectural boundaries between the three systems and the human/external-world boundary.

## Contract 1 — Formation Evidence

**LPS → LFS**

LPS supplies a purpose-built formation evidence projection:

```text
Formation Evidence
├── Funds represented by Positions
└── NAV observations / history
```

A reviewer may separately supply `potential_funds_in_scope` for funds not represented by existing Positions. This is reviewer input, not an LPS factual assertion.

The contract does not expose Transactions, Position → Purpose attribution, transition information, or LTS mechanics.

LFS performs its own Fund Fingerprint construction and Fund-level Pareto pruning inside the LFS boundary.

---

## Contract 2 — Transition Evidence

**LPS → LTS**

```text
Transition Evidence
├── Positions
│   ├── Investor
│   ├── Folio
│   ├── ISIN
│   ├── Units
│   └── valuation observation
├── Transactions
│   └── relevant historical transaction evidence
├── Position → Purpose attribution
└── transition-relevant Fund metadata
```

Transactions themselves are the acquisition/history evidence. No separate acquisition-evidence domain object is introduced unless implementation later earns one.

Fund metadata crossing this boundary is limited by actual LTS consumption. Broader LPS metadata remains technical debt until LTS is fully implemented and its dependencies can be reviewed.

The contract does not expose Fund Fingerprints, TEAM, COMPOSITION, MISSION, FINAL, TARGET, tax calculations, transition recommendations, or transaction instructions.

---

## Contract 3 — Formation Intent

**LFS → LTS**

LFS supplies the selected Composition and committed TARGET capital for each Purpose. The selected Composition mapping is illustrated below:

```text
Formation Intent
├── Purpose A → Composition A
├── Purpose B → Composition A
├── Purpose C → Composition A
├── Purpose D → Composition A
├── Purpose E → Composition A
└── Purpose F → Composition B
```

The Purpose-level mapping is preserved even when several Purposes select the same Composition.

A Composition contains its Team and fund weights. Committed TARGET capital is the reviewed allocation of the observed book plus any explicitly committed additional lump sum, distinct from LPS factual CURRENT attribution; total capital is conserved before execution costs. New money remains prospective, not a Position. The committed monthly_plan is recurring funding intent, not immediate TARGET capital; LTS projects it onto FINAL weights and resolves prospective Purpose-dedicated destinations, including for zero-Position Purposes. The durable reviewed-capital publication binds that decision to the as-of, review revision and source evidence. Contract 3 does not assign Investor, Folio, Position IDs, tax treatment, or transaction actions.

---

## Contract 4 — Transition Proposal

**LTS → Human / Staging**

LTS produces one or more candidate transition simulations. Each contains:

```text
Transition Proposal
├── proposed Position transformation
└── proposed Purpose-attribution transformation
```

A proposed Position may use:

```text
Investor + ISIN + Folio: NEW
```

`NEW` is a proposal marker, not a factual identity and not a fabricated folio number.

The proposal is non-authoritative. It does not mutate LPS and does not execute transactions.

Multiple simulations may coexist. The reviewer selects which proposal, if any, to effect.

LTS does not introduce an `Action` abstraction merely for implementation convenience. Such an abstraction requires a separately demonstrated need.

---

## Contract 5 — Reconciliation / Promotion

**Human + new source evidence → LPS**

After the reviewer effects a selected transition, a subsequent authoritative source import supplies new evidence. LPS reconstructs the resulting factual Positions.

The reconciliation workflow then:

1. automatically detects factual changes and candidate matches to the staged proposal;
2. identifies newly observed Positions, including real folios corresponding to proposal `NEW` markers;
3. presents the proposed Purpose attribution as a reviewer choice; and
4. records the reviewer-accepted Purpose attribution in LPS.

The division is deliberately:

> **Automatic reconciliation. Human attribution acceptance.**

Position facts become authoritative through external evidence and LPS observation.

Purpose attribution becomes authoritative through explicit human acceptance.

Therefore:

> **LTS proposes. External evidence establishes Positions. The human establishes Purpose attribution. LPS records the resulting factual state.**

---

# 4. Ubiquitous language

| Term | Meaning | Owner |
|---|---|---|
| **Transaction** | A factual investment event represented by authoritative source evidence | LPS |
| **Position** | Capital identified by Investor + Folio + ISIN + Slice and established from transactions. The first three parts are the physical holding; the slice is the virtual Purpose-bearing portion | LPS |
| **Purpose** | Family-defined investment purpose | Family / represented in LPS |
| **Purpose Attribution** | Accepted relationship between a Position and a Purpose | LPS |
| **Fund Fingerprint** | LFS behavioural analytical intermediate for an individual Fund | LFS |
| **Team** | Singleton/pair/trio of Funds | LFS |
| **Composition** | Team + complete weights | LFS |
| **MISSION** | Purpose-facing analytical stage assessing whether a Composition can serve a Purpose | LFS |
| **FINAL** | Practical compromise selection among qualified MISSION Compositions | LFS |
| **TARGET** | Formation implied by the committed Purpose state and selected FINAL Compositions | LFS |
| **Transition Evidence** | LPS projection consumed by LTS to understand factual Positions and relevant history | LPS → LTS |
| **Formation Intent** | Purpose → committed TARGET capital and selected Composition supplied by LFS | LFS → LTS |
| **Transition Proposal** | Non-authoritative candidate transformation produced by LTS | LTS |
| **NEW** | Proposal marker indicating that the real folio does not yet exist in the proposed Position identity | LTS |
| **Reconciliation** | Automatic matching of newly observed factual evidence against a transition proposal | LPS / workflow |
| **Promotion** | Human acceptance of Purpose attribution after reconciliation | LPS |

---

# 5. Non-negotiable domain invariants

1. **LPS observes. LFS forms. LTS transitions.**
2. Observed is not inferred.
3. Unknown is not zero.
4. One established Position maps to exactly one Purpose.
5. One Purpose may have zero, one, or many Positions.
6. A Purpose may exist before any Position is assigned to it.
7. Fund Fingerprints belong entirely inside LFS.
8. TARGET is derived only from committed Purpose state + selected FINAL decisions.
9. LTS never chooses the TARGET formation.
10. LTS never mutates factual LPS Positions during simulation.
11. `NEW` is never a factual folio identity.
12. External source evidence establishes Position facts.
13. Human acceptance establishes Purpose attribution.
14. LTS proposals are non-authoritative.
15. LPS remains the authoritative factual home of Transactions, Positions, and accepted Purpose attribution.
16. A downstream convenience must not silently alter an upstream analytical contract.
17. Domain concepts are not invented solely for implementation convenience.

---

# 6. Architectural consequence

The contracts are not merely data-transfer schemas. They are the points at which Lakshya's bounded contexts meet.

Each contract deliberately carries the smallest semantic surface needed by its consumer:

```text
LPS ── Formation Evidence ──► LFS
LPS ── Transition Evidence ─► LTS
LFS ── Formation Intent ────► LTS
LTS ── Transition Proposal ─► Human
Human + evidence ───────────► LPS
```

This is the defining domain boundary of Lakshya.

When a new requirement appears, the first question is not "where can we put this field?" It is:

> **Which bounded context genuinely owns this knowledge, and which contract earns the need for it?**

That question is the primary guard against domain leakage and accidental re-centralization.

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


## Domain-model consequence

The current transition implementation reinforces, rather than replaces, the established language:

- a lot is evidence derived from Transactions, not an alternative authoritative ledger;
- availability and lock status are interpretations that must retain source traceability;
- Purpose mapping is explicit and reviewable;
- a transition slice is an analytical/review artifact, not a factual Position;
- reconciliation does not manufacture Positions; external evidence establishes them;
- promotion of Purpose attribution remains a human-controlled act.

No new generic `Action`, `CurrentState`, or optimizer domain object is required merely because the implementation needs intermediate artifacts.

### Transition Order execution lineage

An LTS Transition Order identifies one proposed economic transfer, not one physical Transaction. Its source holding, planned redemption units, target Investor/Folio/ISIN/Slice and Purpose are fixed guidance. An Order may link to 0..many observed redemption Transactions and 0..many observed purchase Transactions, on different dates and interleaved; order_id is the lineage within a single transition manifest. Actual Transactions remain LPS facts; no physical unit conversion between funds. One verified purchase belongs to one order; a full aggregate redemption can be conserved across order-specific unit allocations. Human linkage confirms the target intent, and explicit CLOSE confirms execution is complete. Recorded monetary differences are evidence for review, not inferred deductions. Established Position attribution still requires LPS promotion of accepted facts; the order status alone is not a Position.

### Observed attribution review

A physical Holding may have one or more accepted virtual Slices, each associated with one Purpose. CAS establishes total units but not their division. An evidence-bound human allocation is a complete replacement of the virtual allocation of one observed Holding, never a Transaction. Verified order lineage suffices for normal new dedicated holdings when all physical units are explained by that lineage; ambiguous shared or residual holdings require an explicit conserving allocation. Closing a Purpose does not delete physical units or source history. A closed Purpose has no active attributed units; remaining capital and SIP are redistributed by human decision.
