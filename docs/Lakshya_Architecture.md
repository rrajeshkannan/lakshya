# Lakshya — Architecture

Lakshya helps a family review its mutual fund investments, typically once a year.
It answers three questions:

- **What do we own today, and which family goals does it fund?**
  LPS (Lakshya Position System) establishes the factual holdings and their Purpose allocation.
- **Which fund mix suits each goal, and how much can we afford to allocate?**
  LFS (Lakshya Formation System) studies fund behaviour and selects a fund mix.
  The family then decides how much funding it can allocate to each Purpose.
- **How do we move from today's holdings to that goal-oriented investment plan?**
  LTS (Lakshya Transition System) proposes practical changes, avoiding unnecessary trades.
  It respects existing holdings and restrictions when planning the transition.

A family goal such as Education or Retirement is called a **Purpose**.
The family decides its desired amount, date (if applicable) and funding.
Lakshya analyses investments and proposes changes for the family to approve.
People carry out any approved transactions outside Lakshya.
The next statement of actual holdings completes the cycle.

This document uses the [C4 model](https://c4model.com/) to explain the system's surroundings and applications.
It then explains their internals and collaboration.
Diagrams are kept with the code using Mermaid.
The [Annual Runbook](Lakshya_Annual_Runbook.md) separately provides practical operating instructions.

Throughout this document, **T** is the chosen observation date for the review.
**CAS** means Consolidated Account Statement and supplies evidence of actual investment transactions.
**NAV** (net asset value) is the price of one fund unit.
**ISIN** identifies a particular fund scheme or plan.
A **folio** is an account with the asset management company (AMC).
**SIP** is a systematic investment plan used here for intended monthly contributions.

## 1. System context

```mermaid
flowchart TB
    H["Family<br/>[Person]<br/>Sets goals and accepts plans"]
    S["CAS provider<br/>[External system]<br/>Account statements"]
    L["Lakshya<br/>[Software system]<br/>Observe, form, transition"]
    N["mfapi.in<br/>[External system]<br/>Historical fund NAVs"]
    P["AMC / investment platform<br/>[External system]<br/>Executes transactions"]
    R["Scheme / tax information<br/>[External source]<br/>Rules and costs"]
    H -->|Intent and approvals| L
    L -->|Evidence and plans| H
    S -->|Full-history CAS| H
    N -->|NAV history| L
    R -->|Rules for verification| H
    H -->|Approved trades| P
    P -->|Transaction evidence| S
    classDef person fill:#08427b,stroke:#052e56,color:#fff
    classDef system fill:#1168bd,stroke:#0b4f91,color:#fff
    classDef external fill:#e2e8f0,stroke:#64748b,color:#172554
    class H person
    class L system
    class S,N,P,R external
```

**Key:** Dark blue identifies people, blue identifies Lakshya, and grey identifies external systems or sources.
Arrows show what is exchanged.

The family obtains its statements and verifies scheme and tax information.
Lakshya obtains historical NAVs from mfapi.in for its analysis.
It supplies the resulting analysis and proposed changes to the family.
The family approves a plan before executing purchases or redemptions through its investment platform.
Only the resulting CAS establishes that a physical transaction has happened.
Moving existing units between family Purposes requires no external transaction.

## 2. Containers

Lakshya runs on the family's computer as five Python command-line applications.
All five use the same local files rather than calling one another as services.
Here a container means an independently run application or a logical file store.
It does not mean a Docker container.

The applications below appear **left to right in the normal annual run order**.
Later observations and any necessary corrections return to LPS as needed.

```mermaid
flowchart LR
    H["Family<br/>operator"]
    subgraph L["Lakshya [Software system]"]
        direction LR
        Q[("CAS PDFs<br/>input/")]
        subgraph R["Annual sequence [Python CLI]"]
            direction LR
            I["LPS<br/>CAS import"]
            O["LPS<br/>Observation"]
            A["LFS<br/>Formation"]
            V["LFS<br/>Purpose<br/>Staging"]
            X["LTS<br/>Transition"]
            I -.-> O -.-> A -.-> V -.-> X
        end
        D[("Durable<br/>data/")]
        W[("Working<br/>output/")]
        Q --> R
        R <--> D
        R <--> W
    end
    H --> R
    classDef cli fill:#1168bd,stroke:#0b4f91,color:#fff
    classDef store fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef person fill:#08427b,stroke:#052e56,color:#fff
    class I,O,A,V,X cli
    class Q,D,W store
    class H person
    style L fill:#f8fafc,stroke:#64748b,color:#172554
    style R fill:#f1f5f9,stroke:#94a3b8,color:#172554
```

**Key:** Blue boxes represent applications, and cylinders represent file stores.
Dashed arrows show the order of human-invoked runs, not direct application calls.
Solid arrows show the operator's control and the shared file dependencies.
The system context shows the external CAS and NAV providers.
The table identifies which application uses each source and store.
The shared `core` Python library supplies common utilities within each application.

| Application | What it reads | What it produces |
|---|---|---|
| LPS CAS import (`lps.cas_import.runner`) | CAS PDFs from `input/`, previous accepted holdings and transactions | Actual transactions and units in `data/lps/`; flags unresolved attribution |
| LPS Observation (`lps.runner`) | Imported book, mfapi.in NAV history, prior order and attribution evidence | Valued holdings, NAV history and reconciled/accepted attribution in `data/` |
| LFS Formation (`lfs.runner`) | Admitted funds, NAV history, goal details, capital currently assigned to each Purpose | One selected fund mix (FINAL) per Purpose in `data/lfs/`; detailed analytical evidence in `output/` |
| LFS Purpose Staging (`lfs.review_runner`) | Current FINAL and existing Purpose capital and monthly commitments | Human-approved revised funding and final Purpose review in `data/lfs/`; review turns in `output/` |
| LTS Transition (`lts.runner`) | Actual holdings and transactions from LPS. Committed funding and FINAL from LFS. Reviewed scheme constraints. | Retention, redemption, investment and SIP plans in `data/`. Tax estimate and order lineage in `data/`. Review working files in `output/`. |

LTS needs evidence from both LPS and LFS to plan a transition.
LPS establishes which existing holdings can actually be retained or sold.
LFS establishes what the family intends to fund.

### Domain model

**Actual holdings and family goals are different things.**
A CAS records actual fund investments but does not establish their family Purpose.
Those units could be intended for Education, Retirement or another Purpose.
Lakshya adds that meaning through virtual Slices.

For example, suppose an investor owns 100 units of Fund A in folio F123.
The NAV is ₹50 per unit.
The family earmarks 40 units for Education and 60 for Retirement.

| Investor | Folio | Fund (ISIN) | Slice | Purpose | Units | Market value |
|---|---|---|---|---|---:|---:|
| Investor A | F123 | Fund A | slice-1 | Education | 40 | ₹2,000 |
| Investor A | F123 | Fund A | slice-2 | Retirement | 60 | ₹3,000 |
| | | | | Total physical holding | 100 | ₹5,000 |

The actual fund account still contains the same 100 units.
Lakshya represents it as two **Positions**, each earmarked for exactly one Purpose.
Changing these earmarks does not involve selling or buying fund units.
The sum of all Slices must equal the physical holding's observed units.

| Concept | What it represents | Responsibility |
|---|---|---|
| Transaction | An actual purchase, redemption or other investment event evidenced by the CAS. A statement can contain multiple genuine events with identical details. | LPS records the facts, including transaction multiplicity. |
| Physical holding | All units of one ISIN in one investor's folio. Identified by Investor + Folio + ISIN. Purchase and redemption lot history belongs to this identity. | LPS derives units from Transactions. |
| Slice | A virtual portion of a physical holding allocated to one Purpose. The first Slice is `slice-1`. | LPS preserves or updates the accepted allocation. |
| Position | A specific Slice of a physical holding. Identified by Investor + Folio + ISIN + Slice. | LPS records units, Purpose and observed valuation. |
| Purpose | A family goal with a name, desired amount, due date (if finite) and monthly contribution. Positions across funds, folios and investors may fund one Purpose. A Purpose may also have no Positions yet. | Family defines intent in LFS; LPS derives actual assigned capital. |
| Fund | One admitted mutual fund scheme/plan, identified by ISIN. | LFS analyses its observed NAV history; LPS supplies that history. |
| Team | A set of one, two or three Funds considered together. | LFS assesses collective behaviour before choosing weights. |
| Composition | A Team with explicit positive weights totalling 100%. For example, 60% Fund A and 40% Fund B. | LFS analyses candidates and selects one FINAL Composition for each Purpose. |
| FINAL | The selected Composition for a Purpose, frozen for the current review. | LFS selects it scientifically; the family can change funding, not this fund mix, during staging. |
| CURRENT | The actual investment book, valued at T with its latest accepted Purpose allocation. | LPS provides the observed facts. |
| TARGET | The committed amount for a Purpose multiplied by its FINAL weights. This is an intended allocation, not an observed holding. | LFS supplies committed funding and FINAL; LTS derives TARGET. |
| Transition Order | A proposed redemption and destination purchase with an order ID. Each leg may correspond to zero, one or many actual transactions. | LTS proposes; LPS reconciles against later CAS evidence. |

Each accepted Position belongs to exactly one Purpose at a time.
A Purpose can have zero Positions, such as a new unfunded goal.
A newly discovered holding remains visibly unassigned until its Purpose is established.

**Formation is not funding, and a plan is not a fact.**
Suppose Education has ₹100,000 of CURRENT capital, with a selected FINAL Composition.
Its FINAL specifies 60% Fund A and 40% Fund B.
The family considers its other Purposes and any available new money.
It then commits ₹120,000 to Education.
Its nominal TARGET is ₹72,000 in Fund A and ₹48,000 in Fund B.

LTS works out how to meet that TARGET using existing and additional money.
It accounts for any restrictions on selling holdings.
Required retention may cause the immediate allocation to differ from the nominal weights.
FINAL itself remains unchanged.
Monthly contributions follow FINAL separately.
Neither new capital nor proposed purchases become factual units until actual evidence arrives.

### Information exchanged between LPS, LFS and LTS

These five information contracts (C1–C5) define what each system needs from the others.
They distinguish evidence, approved intent and proposed execution.
This prevents multiple systems from independently maintaining the same financial fact.

| Contract | From → To | Information and why it is needed |
|---|---|---|
| C1 — Formation evidence | LPS → LFS | Admitted Fund identities and observed NAV histories through T. Exact existing capital by Purpose. LFS evaluates investment behaviour and funding feasibility without needing individual slices or tax lots. The capital projection is calculated in memory from the valued book. |
| C2 — Transition evidence | LPS → LTS | Actual Positions, relevant Transactions, valuation and accepted Purpose allocation. Fund classifications and reviewed restrictions. LTS needs the underlying facts to establish what is available for retention or redemption. |
| C3 — Formation intent | LFS → LTS | Committed TARGET capital by Purpose, FINAL fund weights, complete monthly budget and current review provenance. This is what the family wants to fund. It does not prescribe individual investor, folio or tax-lot assignments. |
| C4 — Transition proposal | LTS → Family | Proposed retained/redeemed slices, orders, additional investment plans and monthly SIP plans. Constraints, tax estimates and the reviewed proposal digest. The family checks feasibility before acting. |
| C5 — Reconciliation and attribution | Family + new CAS → LPS | Explicit acceptance of a wholly retained allocation. Alternatively, actual completed/partial transaction evidence followed by accepted allocation. LPS preserves order lineage and establishes real units from evidence. It records attribution without inventing transactions. |

The [Annual Runbook](Lakshya_Annual_Runbook.md) covers all five application entrypoints and their supporting files.
It explains them from the operator's perspective.

## 3. Components

This section explains how each application fulfils its responsibility.
Components group related Python modules into cohesive parts of each application.
Module names inside the diagrams help maintainers locate the relevant code.

**Key:** Light-blue rectangles represent components, and grey cylinders represent file stores.
Grey rectangles represent external systems.
The enclosing box marks the application boundary.
Arrows show calls or data flow.
Detailed implementation remains in the source and tests, not a separate class inventory.

### 3.1 CAS import container (LPS)

```mermaid
flowchart TB
    P[("CAS PDF<br/>[Store: input/]")]
    subgraph I["CAS import [Python CLI]"]
        A["Parse and validate<br/>[Python, casparser]<br/>cas_import/validation"]
        B["Normalize evidence<br/>[Python]<br/>cas_import/adapter, ledger"]
        C["Preserve and reconcile Slices<br/>[Python]<br/>cas_import/slice_preservation"]
        D["Publish coherent observation<br/>[Python]<br/>cas_import/runner, persistence"]
        A -->|Validated blocks| B
        B -->|Incoming full-history Transactions| C
        C -->|Validated physical totals and accepted allocation| D
    end
    Q[("Factual book<br/>[Store: CSV]<br/>data/lps/")]
    P -->|Reads PDF| A
    Q -->|Prior Transactions and Slices| C
    D -->|Replaces Transactions and Positions individually| Q
    classDef component fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef store fill:#e2e8f0,stroke:#64748b,color:#172554
    class A,B,C,D component
    class P,Q store
    style I fill:#f8fafc,stroke:#64748b,color:#172554
```

LPS starts with the full transaction history for each investor, not expected purchases.
The importer checks the parsed CAS against its printed unit balances and parser warnings.
Every scheme must start with zero units; Lakshya cannot infer missing acquisition history.
It calculates physical holdings from the normalized Transactions.
Both must match printed closing units per physical holding before factual publication.
It replaces that investor's history without affecting any other investor's history.

Existing Purpose allocation is preserved where the evidence makes that safe:

- Unchanged holdings keep their previously accepted Slices and allocations exactly as they were.
  A single-Slice holding keeps its Purpose as its units change.
  A fully redeemed holding has zero units.
- New holdings are initially unassigned.
- A shared holding may have new physical transactions affecting multiple Purposes.
  The family must confirm a complete allocation against the new evidence.
  This applies even when the net unit balance remains unchanged.

Missing or revised prior unit transactions, inconsistent balances and unresolved ambiguity prevent publication.
Two same-date transactions with identical amounts and descriptions can both be genuine.
The importer preserves transaction multiplicity rather than deduplicating by appearance.

### 3.2 Observation and reconciliation container (LPS)

```mermaid
flowchart TB
    subgraph O["Observation and reconciliation [Python CLI]"]
        N["NAV acquisition<br/>[Python]<br/>nav_engine, nav_pipeline, nav_evidence"]
        V["Valuation<br/>[Python]<br/>valuator, valuation"]
        R["Order reconciliation<br/>[Python]<br/>reconciliation"]
        A["Observed attribution<br/>[Python]<br/>observed_attribution, attribution_review"]
        B["Retained acceptance (alternate mode)<br/>[Python]<br/>attribution_promotion"]
        N -->|Observed NAV at T| V
        V -->|Valued observed holdings| R
        R -->|Verified purchase lineage| A
    end
    S["mfapi.in<br/>[External software system]"]
    D[("NAV, factual book, manifests, mapping and receipts<br/>[Store: data/]")]
    S -->|HTTPS NAV history| N
    N -->|Updates NAV JSON| D
    D -->|Reads holdings and applicable NAV| V
    V -->|Writes value and valuation dates| D
    D -->|Reads actual Transactions and order mapping| R
    R -->|Updates execution progress, not units| D
    A -->|Accepts observed allocation, records private receipt| D
    D -->|Reads exact reviewed proposal and current source hashes| B
    B -->|Promotes fully retained Slices, records private receipt| D
    classDef component fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef store fill:#e2e8f0,stroke:#64748b,color:#172554
    class N,V,R,A,B component
    class D store
    style O fill:#f8fafc,stroke:#64748b,color:#172554
    classDef external fill:#e2e8f0,stroke:#64748b,color:#172554
    class S external
```

After import, the family needs to know **how much the holdings are worth at T**.
It also needs to establish **whether transactions from earlier transition plans actually occurred**.
These are separate tasks.

**Valuation:** The transaction-through date and the holdings valuation date are distinct.
A holiday or another missing NAV observation may leave T without a published price.
Use the most recent published NAV on or before T.
Never invent or interpolate a price.
Market value = units × NAV.

A review at T checks that saved values agree with NAV and unit balances.
It also checks for subsequent unit-changing transactions that invalidate the book at T.
LPS fetches NAV history for active holdings in the actual investment book.
Obtain additional admitted fund history separately through the same LPS helper.
A source correction invalidates affected analytical evidence.

**Capital by Purpose:** LFS needs no individual folios or Slices to select a fund mix.
The read-only `lps/purpose_capital.py` helper validates CURRENT at T.
It sums accepted Position values for each declared Purpose, including zero for unfunded Purposes.

It rejects active allocations to undeclared Purposes and invalid valuations.
It uses the latest accepted Purpose allocation rather than reconstructing historical Purpose attribution.
The result is computed in memory rather than stored as a second factual book.

**Reconciliation and attribution:** A proposed order may be executed in parts or remain unexecuted.
Its redemptions and purchases need not arrive in order.
Auto-link an unambiguous single source order or an event exactly covering a source group.
Otherwise require explicit REDEEM/PURCHASE evidence.
A purchase link must match the actual CAS event.
A transaction cannot be consumed twice.
CLOSE is human confirmation after complete redemption and verified purchase.

The actual purchase amount may differ from the proceeds of the redemption.
Report the difference for human review.
Do not assume that fees, tax or surplus cash explain it.

Fully explained new holdings may inherit their single reviewed order-linked Purpose/Slice.
All other ambiguous or residual holdings require a human allocation.
Acceptance receipts record the prior allocation and actual evidence approved by the family.
An unchanged accepted observation is therefore not repeatedly presented for approval.

The alternate retained-acceptance mode handles transitions requiring only internal reassignment of already-owned units.
It validates the exact reviewed proposal against current facts before changing Purpose allocation.
Physical units and transactions remain unchanged.

### 3.3 Formation container (LFS)

```mermaid
flowchart TD
    D[("Scope, NAV history, Purpose intent and observed book<br/>[Store: data/]")]
    subgraph F["Formation [Python CLI]"]
        I["Prepare inputs at T<br/>[Python]<br/>resilient_pipeline, LPS purpose_capital"]
        A["FUND and TEAM<br/>[Python, NumPy, pandas]<br/>mission/team_analysis"]
        B["COMPOSITION and GLOBAL<br/>[Python process pool]<br/>composition_evidence_stage, global_composition_stage"]
        C["MISSION<br/>[Python process pool]<br/>mission_purpose_worker"]
        E["FINAL<br/>[Python, NumPy, pandas]<br/>final/compromise_programming"]
        P["Family FINAL publication<br/>[Python]<br/>final/archival, final/publication"]
        I -->|Admitted Funds and NAV histories| A
        A -->|Surviving Teams| B
        B -->|GLOBAL identities and reusable fingerprints| C
        I -->|Purpose intent and observed capital| C
        C -->|Qualified MISSION candidates| E
        E -->|One selected Composition per Purpose| P
    end
    W[("Fingerprints, frontiers, Achievability, diagnostics and checkpoints<br/>[Store: output/]")]
    D -->|Reads authoritative inputs| I
    B -->|Persists independent work units and GLOBAL| W
    C -->|Persists Purpose evidence| W
    E -->|Persists FINAL evidence and completion marker| W
    P -->|Publishes summary and source/evidence hashes| D
    classDef component fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef store fill:#e2e8f0,stroke:#64748b,color:#172554
    class I,A,B,C,E,P component
    class D,W store
    style F fill:#f8fafc,stroke:#64748b,color:#172554
```

Formation answers **which fund mix is suited to each Purpose**.
The choice is independent of the family's current fund holdings.
The reviewer scope includes every active held fund and any additional candidates.
Each row explicitly declares Formation eligibility alongside its fund classification.
LFS checks complete active-holding coverage before loading eligible histories.
Only eligible funds enter FUND and downstream Formation calculations.
Excluded holdings still contribute observed Purpose capital; LTS uses their classifications.
LTS repeats the same completeness validation at its own boundary.
Its existing retain-and-cascade rules determine redemption from FINAL and lot restrictions.
It compares historical fund behaviour, not past transactions of the family.
It progressively narrows individual fund choices to one weighted mix per Purpose.

Formation uses two complementary lenses to compare the observed behaviour of funds.
**Elevation** measures growth experienced over rolling periods.
**Protection** measures the depth and frequency of falls from previous peaks.
A candidate can be removed if another is at least as good on every dimension.
The other candidate must be strictly better on at least one dimension.
Neither lens predicts the future.

| Stage | Question | Production rule |
|---|---|---|
| FUND | Which individual funds are worth combining? | Start from funds admitted by the family. Measure Elevation and Protection across 40 dimensions. Remove dominated candidates using Pareto comparison. Audit evidence explains the decision. |
| TEAM | Which combinations of funds behave well together? | Form every unique single-fund, two-fund and three-fund Team of FUND survivors. Compute the native collective NAV and apply the same 40-dimension comparison. |
| COMPOSITION / GLOBAL | How much should each member of a Team receive? | Test all positive weights in 5% steps. Teams of 1, 2 or 3 funds have 1, 19 or 171 candidates respectively. Store their measured behaviour (fingerprints) in working files. Retain the overall non-dominated frontier across all Teams. |
| MISSION | Could the Composition support this particular goal? | For a dated goal, calculate the required return from its target and current capital. Include the explicit monthly contribution (including zero). Require the historically observed upper return to meet or exceed that required return. Then compare Protection only. Open-ended goals skip the return requirement. |
| FINAL | Which remaining Composition offers the closest balance to the ideal? | Rank each metric relative to the candidates. Choose the mix closest to the ideal across the selected metrics. The combined distance determines the winner. No extra elimination or human preference weights. |

For a finite Purpose, **Achievability** compares required annual return with observed historical growth.
It derives the required return from the desired amount, existing capital and monthly contributions.
The observed growth comes from the selected Composition.
Achievability indicates how demanding the goal is, not its probability of success.
Purpose Staging can improve Achievability by changing funding without selecting another Composition.

**Scientific specification** (the details below enable a maintainer to reproduce the same decisions):

- Elevation measures growth using rolling compound annual growth rates (CAGR).
  CAGR = (end NAV / start NAV)^(1/years) − 1.
  Use the latest real observation on or before the lookback date.
  Seven upward metrics are min, P25, median, P75, max, mean and positive-period percentage.
  Evaluate each at 3/5/7/10 years, giving 28 dimensions.
- Protection measures severity: 1 − NAV / running high-water mark.
  Six downward dimensions are median, P75, P90, P95, P99 and max severity.
  Six more measure proportions of observations at or above 5/10/15/20/25/30% severity.
  This gate has no benchmark or recovery-time lens.
- Weak Pareto dominance requires A to be no worse than B on every declared dimension.
  A must also be strictly better on at least one dimension to displace B.
  Otherwise both may survive, and remaining non-dominated candidates constitute the frontier.
  Missing or non-finite evidence cannot establish dominance.
  Use streaming frontiers where needed without changing the scientific surface.
  Audit explanations come from the same comparator pass.
- **Native NAV progression is intentional.**
  TEAM(t) = sum of member NAV(t).
  COMPOSITION(t) = sum of weight × member NAV(t).
  Use the union of actual dates over common observed history.
  Use the last known print per member.
  Do not normalize NAVs to a common starting value.
  These native-price aggregates are not conventional initial-capital-weighted portfolio returns.
  Independently rescaling one member's NAV can change these native-price aggregates.
  This is an owner-approved design, not a defect to silently correct.
- MISSION derives a finite horizon in whole years from the due date.
  Choose the longest supported analytical horizon that does not exceed it (3/5/7/10 years).
  An open-ended Purpose uses a fixed 7Y analytical horizon.
  No supported analytical horizon exists for a period shorter than 3Y.
  Solve for the return required to reach the goal from current capital and end-of-month contributions.
  Zero required return is sufficient if funding alone reaches the goal.
  Achievability is qualitative observed evidence, not a likelihood or forecast.
- FINAL applies compromise programming.
  The ideal point (Utopia) would score best on every metric simultaneously.
  Real candidates seldom achieve that ideal across all metrics.
  Seven Elevation metrics use the selected horizon.
  All twelve native Protection metrics also participate, giving up to 19 axes (spokes).
  Convert each metric to an average-tie percentile desirability x in [0,1].
  Reverse adverse metrics so higher is always better.
  Remove constant axes within the declared tolerance.
  The gap from the ideal on an axis is regret = 1 − x.
  Choose the minimum unweighted Euclidean distance: L2 = sqrt(sum(regret²)).
  Break ties by smallest maximum regret (L-infinity), then Composition identity.
  Sensitivity diagnostics include the joint frontier and alternate Lp distances (1 to 10 by 0.25).
  They also include leave-one-spoke and deterministic bootstrap (5,000 default).
  These diagnostics are not additional elimination rules or forecasts.
- Exactly one fully evidenced MISSION survivor is a valid `singleton_survivor`, without asserting comparative robustness.
  One varying spoke is valid, but the leave-one-spoke diagnostic is unavailable.
  Multiple indistinguishable candidates with no varying dimensions are an error.
  Incomplete selected axes or no survivors are also errors.
  Do not choose arbitrary winners.

The scientific specification governs metrics, weight grid, percentile semantics, tie-breaks, bootstrap and historical cutoffs.
Change these decisions only through an explicitly agreed versioned specification and tests.

### 3.4 Purpose Staging container (LFS)

```mermaid
flowchart TB
    D[("Current FINAL, Purpose intent and observed capital<br/>[Store: data/]")]
    W[("Dated working review and immutable JSON turns<br/>[Store: output/]")]
    subgraph R["Purpose Staging [Python CLI]"]
        I["Validate and initialize<br/>[Python]<br/>final/publication, purpose_staging_adapter"]
        T["Apply human turn<br/>[Python, Decimal]<br/>purpose_staging/staging"]
        V["Present consequences<br/>[Python]<br/>review_surface, staging_history"]
        C["Commit reviewed capital<br/>[Python, Decimal]<br/>staging, reviewed_capital"]
        I -->|Baseline| T
        T -->|Revised allocation and Achievability| V
        V -->|Human approval and both pools zero| C
    end
    D -->|Valid whole-family publication and observed capital| I
    W -->|Reads existing working state and human input| T
    V -->|Writes next input, comparison and snapshot| W
    C -->|Publishes committed intent and reviewed capital| D
    classDef component fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef store fill:#e2e8f0,stroke:#64748b,color:#172554
    class I,T,V,C component
    class D,W store
    style R fill:#f8fafc,stroke:#64748b,color:#172554
```

Formation chooses the fund mix that will serve each declared Purpose.
Purpose Staging lets the family decide **existing capital and monthly SIP allocations per Purpose**.
It shows the effect on Achievability before the family commits.
The selected FINAL, desired amount and due date stay fixed.

There are two distinct common pools: one for capital and another for monthly commitments.
For example, the family releases ₹20,000 of capital from one Purpose.
It also releases ₹1,000 of monthly SIP from that Purpose.
Both become available for allocation to other Purposes.

The family may also declare new lump-sum money and new monthly contributions.
It chooses percentages of the available pools in each review turn.
No Purpose is automatically prioritised.

Both pools conserve resources separately:

- Staged capital + capital pool = initial displayed capital + prospective lump sum.
- Staged monthly SIP + SIP pool = initial budget + prospective monthly SIP.

New-money amounts entered on subsequent turns replace earlier cumulative commitments.
The review does not automatically add them a second time.
Acquisitions in a turn share the available pool once.
Rounding to paise is deterministic and retains the total.

After every turn, Achievability is recalculated against the revised capital and SIP.
It uses the same FINAL.
A positive finite target may temporarily have no capital or monthly SIP during staging.
Its status is unfunded; a required return cannot be calculated until funding returns.
Each completed turn is preserved as one versioned JSON snapshot under `simulations/`.
It contains exact submitted CSV input, working state, and structured evidence tables.
CSV remains the operator interface for the current review and proposed changes.
Hashes preserve the generated table contents for byte-exact recovery of missing views.
The pending input is retained until the snapshot is atomically published.
Working state must match its completed snapshot before another turn or COMMIT.
Recovery never rolls back financial allocations.
Changes of mind are handled through another release/acquisition turn.

COMMIT requires both pools to be empty and the family's explicit approval.
Positive finite targets must have capital or planned monthly funding before commitment.
Until then, the review is working state, not an instruction to LTS.

`reviewed_capital.json` preserves exact TARGET amounts using the LPS valuation residual policy.
It also records source hashes, revision, commitment totals and `COMMITTED` status.
A PREPARING or stale publication cannot authorize LTS.
The commit also publishes `approved_purpose_review.csv`.
This is a human-readable dated projection of verified current and approved funding,
the selected FINAL and before/after Achievability.
The committed marker records the report hash.
The report uses rounded display amounts and percentages, not exact hand-off values.
LTS consumes reviewed capital, not the report.
Only the latest approved review is durable in the active folder;
turns remain transient and earlier approvals are retained in the private annual archive.

A review with no changes preserves the exact observed capital.
A fully released Purpose has zero committed capital.
The Purpose CSV holds goal details.
Reviewed capital stores the approved funding.
The actual LPS book remains unchanged.

### 3.5 Transition container (LTS)

```mermaid
flowchart TD
    D[("Economic CURRENT and committed FINAL/funding<br/>[Store: data/]")]
    subgraph T["Transition [Python CLI]"]
        I["Validate and build TARGET<br/>[Python, Decimal]<br/>current_input, formation_intent"]
        L["Derive FIFO lots and restrictions<br/>[Python]<br/>lots, physical_transaction_history"]
        C["Retain and cascade<br/>[Python, Decimal]<br/>allocation_cascade"]
        A["New lump sum and monthly plan<br/>[Python, Decimal]<br/>additional_investment, monthly_investment"]
        P["Check rules and estimate tax<br/>[Python]<br/>purchase_constraints, tax_preflight"]
        E["Publish review and order lineage<br/>[Python]<br/>execution_playbook, runner"]
        I -->|Physical supply and nominal TARGET| L
        L -->|Available and restricted supply| C
        C -->|Remaining gaps and destination intent| A
        C -->|Materialized slices| P
        A -->|Prospective purchase amounts| P
        P -->|Checks and estimated tax evidence| E
        C -->|Slice and redemption proposals| E
        A -->|Lump-sum and SIP proposals| E
    end
    D -->|Reads valued book, actual Transactions, reviewed intent, rules| I
    E -->|Writes LTS artifacts and LPS transition order manifest| D
    classDef component fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef store fill:#e2e8f0,stroke:#64748b,color:#172554
    class I,L,C,A,P,E component
    class D store
    style T fill:#f8fafc,stroke:#64748b,color:#172554
```

LTS turns the family's funding decisions into a practical transition from CURRENT to TARGET.
LTS is not a second fund selection process.
It begins by identifying which existing holdings can be reused.
It does not assume the family must sell everything and repurchase the FINAL funds.

For planning, all existing holdings belong to a common family pool regardless of prior attribution.
Existing chosen holdings and restricted lots are retained first.
LTS can propose assigning a Slice to another Purpose without selling the physical units.

Retain-and-cascade adjusts the **immediate** funded allocation to absorb retained surplus or necessary restrictions.
It preserves each committed Purpose budget and records the reasons for differences from FINAL.
Proposed redemption proceeds and additional capital fund the remaining gaps proportionally.
Actual units and value are conserved.
Expected additional money is not treated as units already held.

**Which units can be sold?**
LTS derives purchase lots from actual transactions within each physical holding.
FIFO (first in, first out) means the oldest available units are considered sold first.
The lot model restricts Equity Linked Savings Scheme (ELSS) units before their third acquisition anniversary.
It restricts non-ELSS equity through 365 days under family policy.
That family policy is not a statutory prohibition.
Do not skip restrictions when the production ledger is missing or inconsistent.
Materialize locked and unlocked units separately at three-decimal execution precision.
Never transfer a rounding residual from locked units to executable redemptions.
Reject holdings that cannot be represented exactly at that precision.
Validate executable redemptions against unlocked lots before writing the plan.

**Who holds the proposed allocation?**
Retained holdings keep their Investor/Folio/ISIN.
The existing-money cascade attempts balanced investor exposure without moving retained ownership.

New lump sums and monthly commitments separately follow the family 50:50 investor policy.
The investor allocation is calculated to paise precision.
Monthly SIP uses the original FINAL weights, independent of immediate cascade adjustments.

A new investment reuses a folio only if dedicated to the same Investor/Purpose/ISIN.
The folio must remain compatible with planned attribution.
Redemption proceeds, new lump sums and monthly SIP apply the same destination rule.
Otherwise the plan uses a placeholder: `NEW_FOLIO_<INVESTOR>_<PURPOSE>_<ISIN_SUFFIX>`.
It remains a placeholder until LPS observes an actual folio.
This preserves Purpose-specific acquisition chronology and avoids unnecessary physical trades.

**Can the proposed purchases be made, and what tax might arise?**
Purchase preflight uses one operator-maintained row per ISIN for lump-sum, monthly SIP and additional purchase minima.
It reports missing rules for all FINAL-selected funds and proposed amounts below the applicable minimum.
It does not check increments, expiry dates or other execution eligibility.
It never silently rounds or reallocates the approved plan.
Recheck actual proceeds and constraints at execution.

LTS saves the structured tax estimate durably for the family's tax planning.
It remains available even after working files are cleared.
The financial year follows the observation date.
Historical FIFO acquisition costs and estimated gains are separated by investor and asset class.
The equity-only reference scenario assumes the full annual allowance and a fixed rate.
Debt/other tax and tax-specific cost adjustments require independent review.
It establishes neither actual tax liability nor applicable law for the execution year.

**When does the plan become reality?**
LTS publishes proposals, not trades or actual holdings.
For fully retained allocations, LPS can accept the reviewed manifest against current source evidence.
LPS then updates the internal earmarks to reflect the accepted allocation.
After external purchases or redemptions, later CAS establishes the actual units.
Verified order linkage or explicit human attribution completes the cycle.
LTS does not alter LPS Transactions or Positions.

## 4. Annual review and subsequent observations

```mermaid
sequenceDiagram
    actor H as Family operator
    participant I as LPS CAS import
    participant O as LPS observation
    participant F as LFS formation
    participant V as LFS review
    participant T as LTS transition
    participant P as External platform
    H->>I: Full-history CAS for each investor (date T)
    I-->>H: Validated Transactions and units, or attribution exception
    H->>O: Reprice and reconcile at T
    O-->>H: Economic CURRENT and unresolved evidence
    H->>F: Run complete family formation at T
    F-->>H: Published FINAL per Purpose
    H->>V: Initialize against current whole-family FINAL
    loop Human-controlled funding turns
        H->>V: Release/acquire capital and SIP, optionally add money
        V-->>H: Allocation, pools and Achievability comparison
    end
    H->>V: Explicit commit with both pools zero
    V-->>H: Durable committed funding intent
    H->>T: Generate transition at T
    T-->>H: Review proposal, purchase checks, tax estimate and digest
    H->>O: Accept reviewed fully retained attribution
    O-->>H: Accepted slices, unchanged physical units
    H->>P: Execute approved transactions externally
    loop Later actual observations
        P-->>H: Actual transaction / statement evidence
        H->>I: Import full history at new observation date
        H->>O: Link actual legs and review attribution / CLOSE
        O-->>H: Updated factual book and order progress
    end
```

**Key:** Solid arrows show operator requests and execution, while dashed arrows show results and evidence.
Each request is a separate command reading shared local files.
Preserve the previous durable record and clear completed working files before the first annual run.
Review turns, intermediate evidence and restart files stay available throughout the run.
Later CAS observations may occur between annual formation reviews.
They do not automatically trigger a new Formation.

A Purpose may be fulfilled, for example when Education fees have been paid.
LPS first observes any actual redemptions associated with the fulfilled Purpose.
The family reallocates remaining capital and freed monthly SIP through the common pools.
Remove a fulfilled Purpose only when no active Position belongs to it.
Its monthly commitment must also be resolved.
Retirement can receive the excess if the family wishes.
There is no automatic priority or redistribution.

## 5. Persistence and recovery

Files have different lifetimes based on their role in the annual cycle.
`input/` contains externally supplied raw evidence, kept privately.
`data/` contains durable facts, accepted decisions and enduring configuration.
`output/` contains the working state of the current exercise, including proposed human inputs.
A human-written file can be durable or transient depending on its authority.
The family versions durable outcomes privately.

| Location | Lifetime and authority |
|---|---|
| `input/` | Original private CAS evidence; never commit it or passwords. |
| `data/nav/` | Durable observed historical NAVs, not a disposable calculation cache. |
| `data/lps/` | Durable factual Transactions/Positions, reviewer scope/constraints, transition manifest and settlement mapping. `attribution_acceptances/` is private durable evidence (Git-ignored). |
| `data/lfs/` | Purpose intent, current FINAL archive, reviewed capital, approved Purpose review and manifest. The manifest contains only prepared input and whole-family FINAL provenance. These are durable decisions and hand-off evidence. |
| `data/lts/` | Durable reviewed materialized slices, cascade explanation and execution playbook. Separate optional investment and monthly plans, tax estimate and manifest. |
| `output/` | Transient fingerprints, stage/frontier CSVs, per-Purpose evidence, audit/logs, `.runtime`, checkpoints, local review inputs and turn history. |

The Position book combines observed physical facts, accepted Slice attribution and valuation.
Physical units derive from Transactions; allocation of units among virtual Slices is an accepted decision.
Only LPS publishes the Position book following observation or explicit acceptance.
The transition manifest is produced by LTS and updated by LPS with verified execution evidence.
The settlement mapping supplies human order linkage, not attribution of independent purchases.
The [Annual Runbook](Lakshya_Annual_Runbook.md) sequences the input and review loops.

The Historical Snapshot preserves the family's completed review in private version history.
It is not another application or ledger.
Clear completed `output/` contents **only before the first CAS import of each fresh annual sequence**.
The clearance includes hidden files.
Never clear it between applications, review turns or retries.
A private copy of completed working evidence is optional.
At LTS publication, the execution CSVs add the observation date and locally
persisted scheme names beside the canonical ISINs.
This human-facing projection does not alter orders, funding, or settlement identity.
Missing names remain blank; artifact hashes bind the actual published CSV bytes.

Annual runners summarize what completed, outstanding attention, files to inspect and the next action.
The common CLI wrapper appends each summary to `output/annual_run.log`.
It retains chronological outcomes, including failures and review turns, only for the current annual exercise.
It is an informational journal, never an input to financial decisions or recovery validation.
Unexpected exceptions retain their original traceback and exit behavior.
Input/state exceptions and unexpected errors record diagnostic details separately in transient `output/.runtime/`.

**Restart after interruption:** Formation can be computationally expensive.
Completed valid calculations can be reused within the same run.
Each Composition is computed in an isolated worker job.
The Formation coordinator freezes input provenance in `data/lfs/manifest.json`.
It records execution progress separately in `output/.runtime/formation_run.json`.
Purpose workers receive explicit workspace paths and the observation date.
They read durable input provenance rather than runtime progress.
Its completion marker is published only after all its evidence.
On restart, truncated or incompatible work must be recomputed.
Preserve checkpoint seams and deterministic equality across worker counts.
Cheap Purpose capital projections are recomputed in memory without a redundant snapshot file.

A changed date, normalized NAV universe or history invalidates reuse.
MISSION digests bind stable Purpose inputs, excluding runtime metadata.
FINAL checkpoints bind date/horizon, survivor and fingerprint bytes, bootstrap options and output hashes.
Whole-family FINAL publication binds current source evidence and local FINAL/Achievability hashes.
It also binds the complete normalized Fund scope, including eligibility decisions.
Only admitted funds contribute historical analytical NAV evidence through T.
The durable reviewed capital publication carries this source provenance through LTS.
Partial research cannot authorize annual staging.
The full family publication drops closed Purpose rows.

Shared `core/persistence.py` supports atomic single-file publishing.
Completion markers are written last, but multi-file publication is still not atomic.
Only one operator or writer may work at a time.
A changed or stale review must be regenerated, not bypassed.
Deliberately archive or retire prior order lineage before overwriting it with a differing nonempty proposal.
Exact replay preserves execution evidence.

**Known boundaries and limitations:**

- CAS and staging multi-file crash recovery require manual recovery from a coherent backup.
  Reusable workspace input identity does not inventory the contents of every intermediate sidecar.
- Partial aggregate cross-order redemptions or combined purchases can be ambiguous and require explicit reconciliation.
  There is no automatic cash ledger or reconstruction of historical Purpose attribution.
  There is no automatic restore-by-turn mechanism or closure optimizer.
- The family maintains the purchase rules, which cover amount constraints only.
  The model and CI do not establish current tax-law correctness or actual exit costs.
  They do not establish bank proceeds, AMC acceptance or full family performance.
  Do not invent missing facts.
- LPS, LFS and LTS retain separate responsibility boundaries.
  Do not introduce a new framework or wider schemas just to reduce file count.
  Add complexity only for a proven functional or operational need.

## 6. Verification

Verify the implemented contracts using `python -m pytest -q` from the repository root.
Component tests cover scientific calculations, evidence validation, allocation, persistence and reconciliation.
System scenarios exercise complete annual and subsequent observation flows.
System acceptance uses isolated synthetic workspaces, actual CLI processes, synthetic NAVs and normalized CAS events.
It neither copies real family data nor submits trades.

| Case | Required outcome |
|---|---|
| SYS-01 | Initial observation establishes two investors/holdings from CAS and accepts unassigned attribution. |
| SYS-02 | Genuine FUND → FINAL formation; no post-T NAV, correct whole-family publication. |
| SYS-03 | Review releases/acquisitions, additional funding, unbalanced commit rejection, frozen FINAL, committed intent. |
| SYS-04 | Lots/restrictions, all three purchase paths, plan/order agreement and exact budget conservation; no factual writes. |
| SYS-05 | Retained acceptance; multi-tranche actual legs, monetary difference, explicit CLOSE, observed promotion, no replay. |
| SYS-06 | Separate actual additional investment observation and accepted attribution, not redemption funding. |
| SYS-07 | Missing FINAL/MISSION evidence: valid resume and rejection of invalid resume; recover identical scientific bytes. |
| SYS-08 | Changed intent and partial FINAL cannot authorize annual review. |
| SYS-09 | Multi-Fund/multi-survivor progression; independently verify L2/L-infinity and historical cutoff. |
| SYS-10 | One- and two-worker cold computations produce identical scientific artifacts. |
| SYS-11 | Interrupted Composition computation reuses only completed valid work; truncated work is recomputed. |
| SYS-12 | Changed historical NAV rejects incompatible reuse without overwriting valid prior outputs. |
| SYS-13 | Equity restrictions apply to individual recent FIFO lots, not the whole Fund. |
| SYS-14 | ELSS lot restrictions preserve locked units. |
| SYS-15 | Changed shared holding requires conserved, evidence-bound allocation; reject stale/incorrect input without factual replacement. |
| SYS-16 | Interrupted CAS pair publication is detected; coherent backup restoration and replay recover. |
| SYS-17 | LTS refuses inconsistent factual source after interrupted publication. |
| SYS-18 | Later offsetting unit events cannot authorize planning at an earlier observation boundary. |
| SYS-19 | Complete first-year plan, external execution evidence, closed orders and accepted observed attribution. |
| SYS-20 | New annual NAV/actual consumption determines real CURRENT; stale analytical/review evidence rejected. |
| SYS-21 | Human closes a fulfilled Purpose only through residual corpus and SIP redistribution. |
| SYS-22 | Preserve old order lineage before replacement; accepted retained attribution leaves Transactions unchanged. |
| SYS-23 | Remove a closed Purpose only after its allocation is resolved. New FINAL excludes it. Old committed review cannot authorize a new plan. |
| SYS-24 | Delete prior completed output, including hidden files, before the next CAS. All durable file hashes survive. The next annual cycle and closure succeed without restoring output. |

System scenario sources: [annual lifecycle](../python/tests/system/test_annual_lifecycle.py), [comparative/recovery](../python/tests/system/test_comparative_recovery.py), [factual safety](../python/tests/system/test_factual_safety.py), [annual continuity](../python/tests/system/test_annual_continuity.py).
Controlled write/interruption tests are not simulations of every OS/storage failure.
Actual PDF parsing, external connectivity and actual family correctness remain operational checks.

Optional performance baseline, only when needed:

```bash
python -m pip install -e ".[test]" psutil
python python/tests/system/benchmark_lfs.py --report /tmp/lfs-benchmark.json
```

The benchmark measures cold one-/two-worker, warm full and MISSION resume time.
It records sampled process-tree RSS and disk footprint.
It checks identical scientific outputs and zero new fingerprints in the warm full run.
Small synthetic cases are not a real-family capacity promise.
Summed process memory may count shared pages more than once.
Measure actual private workloads before optimizing.
Treat any failure as a finding.
Do not revise an expected financial result just to make CI green.

---

Release history and superseded engineering proposals remain in Git, not in this live architecture.
