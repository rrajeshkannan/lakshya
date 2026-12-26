# Lakshya — Architecture

Lakshya helps a family answer three questions about its mutual fund investments, typically once a year:

- **What do we own today, and which family goals does it fund?**\
  LPS (Lakshya Position System) establishes the facts.
- **How should we invest for each goal, and how much can we afford to allocate?**\
  LFS (Lakshya Formation System) studies fund behaviour,\
  selects a fund mix and lets the family decide funding.
- **How do we move from what we own to that goal-oriented investment plan?**\
  LTS (Lakshya Transition System) proposes practical changes, avoiding unnecessary trades while respecting existing holdings and restrictions.

A family goal such as Education or Retirement is called a **Purpose**.\
The family decides its desired amount, date (if applicable) and funding.\
Lakshya analyses and proposes; people approve and carry out any transactions outside Lakshya.\
The next statement of actual holdings completes the cycle.

This document follows the [C4 model](https://c4model.com/), moving from the system's surroundings to its applications,\
their internals and their collaboration. Diagrams are kept with the code using Mermaid.\
The [Annual Runbook](Lakshya_Annual_Runbook.md) is the separate, practical guide for operating the system.

Throughout this document, **T** is the chosen observation date for the review.\
**CAS** means Consolidated Account Statement; it supplies actual investment transactions.\
**NAV** (net asset value) is the price of one fund unit.\
**ISIN** identifies a particular fund scheme/plan; a **folio** is an account with the asset management company (AMC).\
**SIP** is a systematic investment plan, used here for intended monthly contributions.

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

**Key:** dark blue = person; blue = Lakshya;\
grey = external system or information source. Arrows show what is exchanged.

The family obtains its statements and verifies scheme and tax information.\
Lakshya obtains historical NAVs from mfapi.in and supplies analysis and proposed changes to the family.\
When the family approves a plan, it executes any purchases or redemptions through its investment platform.\
Only the resulting CAS can establish that a physical transaction has happened.\
Moving existing units between family Purposes internally, by contrast, requires no external transaction.

## 2. Containers

Lakshya runs on the family's computer as five Python command-line applications.\
All five use the same local files; they do not call one another as services.\
Here a container is an independently run application\
or a logical file store, not a Docker container.

The applications below are arranged **left to right in the normal annual run order**.\
Later observations and corrections return to LPS as needed.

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

**Key:** blue boxes = applications; cylinders = file stores;\
dashed arrows = order of human-invoked runs, not direct application calls.\
Solid arrows show the operator's control of the applications and their shared file dependencies.\
External CAS and NAV providers are shown in the system context;\
the table below identifies exactly which application uses each source and store.\
The shared `core` Python library supplies common utilities within each application.

| Application | What it reads | What it produces |
|---|---|---|
| LPS CAS import (`lps.cas_import.runner`) | CAS PDFs from `input/`, previous accepted holdings and transactions | Actual transactions and units in `data/lps/`; flags unresolved attribution |
| LPS Observation (`lps.runner`) | Imported book, mfapi.in NAV history, prior order and attribution evidence | Valued holdings, NAV history and reconciled/accepted attribution in `data/` |
| LFS Formation (`lfs.runner`) | Admitted funds, NAV history, goal details, capital currently assigned to each Purpose | One selected fund mix (FINAL) per Purpose in `data/lfs/`; detailed analytical evidence in `output/` |
| LFS Purpose Staging (`lfs.review_runner`) | Current FINAL and existing Purpose capital and monthly commitments | Human-approved revised funding in `data/lfs/`; review turns in `output/` |
| LTS Transition (`lts.runner`) | Both actual holdings/transactions from LPS and committed funding/FINAL from LFS, scheme constraints | Retention, redemption, investment and SIP plans, tax estimate and order lineage in `data/`; review working files in `output/` |

LTS needs both branches of evidence: LPS tells it what can actually be retained or sold,\
while LFS tells it what the family intends to fund.

### Domain model

**Actual holdings and family goals are different things.** A CAS records investments in real fund accounts;\
it does not say whether those units are intended for Education,\
Retirement or some other Purpose. Lakshya adds that meaning through virtual Slices.

For example, suppose an investor owns 100 units of Fund A\
in folio F123, at a NAV of ₹50.\
The family decides to earmark 40 units for Education and 60 for Retirement.

| Investor | Folio | Fund (ISIN) | Slice | Purpose | Units | Market value |
|---|---|---|---|---|---:|---:|
| Investor A | F123 | Fund A | slice-1 | Education | 40 | ₹2,000 |
| Investor A | F123 | Fund A | slice-2 | Retirement | 60 | ₹3,000 |
| | | | | Total physical holding | 100 | ₹5,000 |

The actual fund account still contains the same 100 units.\
Lakshya represents it as two **Positions**, each earmarked for exactly one Purpose.\
Changing these earmarks does not involve selling or buying fund units.\
The sum of all Slices must equal the physical holding's observed units.

| Concept | What it represents | Responsibility |
|---|---|---|
| Transaction | An actual purchase, redemption or other investment event evidenced by the CAS. A statement can contain multiple genuine events with identical details. | LPS records the facts, including transaction multiplicity. |
| Physical holding | All units of one ISIN in one investor's folio. Identified by Investor + Folio + ISIN; purchase and redemption lot history belongs to this identity. | LPS derives units from Transactions. |
| Slice | A virtual portion of a physical holding allocated to one Purpose; the first Slice is `slice-1`. | LPS preserves or updates the accepted allocation. |
| Position | A specific Slice of a physical holding, identified by Investor + Folio + ISIN + Slice. | LPS records units, Purpose and observed valuation. |
| Purpose | A family goal with a name, desired amount, due date (if finite) and monthly contribution. One Purpose may be funded by Positions across funds, folios and investors, or have none yet. | Family defines intent in LFS; LPS derives actual assigned capital. |
| Fund | One admitted mutual fund scheme/plan, identified by ISIN. | LFS analyses its observed NAV history; LPS supplies that history. |
| Team | A set of one, two or three Funds considered together. | LFS assesses collective behaviour before choosing weights. |
| Composition | A Team with explicit positive weights totalling 100%, such as 60% Fund A and 40% Fund B. | LFS analyses candidates and selects one FINAL Composition for each Purpose. |
| FINAL | The selected Composition for a Purpose, frozen for the current review. | LFS selects it scientifically; the family can change funding, not this fund mix, during staging. |
| CURRENT | The actual investment book, valued at T with its latest accepted Purpose allocation. | LPS provides the observed facts. |
| TARGET | The committed amount for a Purpose multiplied by its FINAL weights. This is an intended allocation, not an observed holding. | LFS supplies committed funding and FINAL; LTS derives TARGET. |
| Transition Order | A proposed redemption and destination purchase with an order ID; each leg may correspond to zero, one or many actual transactions. | LTS proposes; LPS reconciles against later CAS evidence. |

Each accepted Position belongs to exactly one Purpose.\
A Purpose can have zero Positions (e.g. a new goal not yet funded).\
A newly discovered holding with no established Purpose remains visibly unassigned until resolved.

**Formation is not funding, and a plan is not a fact.**\
Suppose Education has ₹100,000 of CURRENT capital and FINAL is 60% Fund A / 40% Fund B.\
The family commits ₹120,000 after reviewing its other Purposes and available new money.\
Its nominal TARGET is then ₹72,000 and ₹48,000 respectively.\
LTS works out how to meet that TARGET using existing and additional money,\
taking account of restrictions on selling holdings.\
The immediate allocation may differ from the nominal weights if holdings need to be retained;\
FINAL itself remains unchanged. Monthly contributions follow FINAL separately.\
Neither the new capital nor the proposed purchases become factual units until actual evidence arrives.

### Information exchanged between LPS, LFS and LTS

These five information contracts (C1–C5) define what each system needs from the others.\
They distinguish evidence, approved intent and proposed execution\
so that the same financial fact is not independently maintained in multiple systems.

| Contract | From → To | Information and why it is needed |
|---|---|---|
| C1 — Formation evidence | LPS → LFS | Admitted Fund identities and observed NAV histories through T; exact existing capital by Purpose. LFS evaluates investment behaviour and funding feasibility without needing individual slices or tax lots. The capital projection is calculated in memory from the valued book. |
| C2 — Transition evidence | LPS → LTS | Actual Positions, relevant Transactions, valuation, accepted Purpose allocation, fund classifications and reviewed restrictions. LTS needs the underlying facts to establish what is available for retention or redemption. |
| C3 — Formation intent | LFS → LTS | Committed TARGET capital by Purpose, FINAL fund weights, complete monthly budget and current review provenance. This is what the family wants to fund; it does not prescribe individual investor, folio or tax-lot assignments. |
| C4 — Transition proposal | LTS → Family | Proposed retained/redeemed slices, orders, additional investment and monthly SIP plans, constraints, tax estimates and the reviewed proposal digest. The family checks feasibility before acting. |
| C5 — Reconciliation and attribution | Family + new CAS → LPS | Explicit acceptance of a wholly retained allocation, or actual completed/partial transaction evidence followed by accepted allocation. LPS preserves the order lineage, establishes real units from evidence and records attribution without inventing transactions. |

All five application entrypoints and their supporting files are covered\
from an operator's perspective in the [Annual Runbook](Lakshya_Annual_Runbook.md).

## 3. Components

This section explains how each application fulfils its responsibility. Components group related Python modules;\
the module names inside the diagrams are starting points for a maintainer reading the code.

**Key:** light-blue rectangles = components; grey cylinders = file stores; grey rectangles = external systems;\
enclosing box = application boundary. Arrows show calls or data flow.\
The detailed implementation remains in the source and tests rather than a separate class inventory.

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

LPS starts with the full transaction history for each investor, not a list of expected purchases.\
The importer checks the parsed CAS against its printed unit balances and parser warnings.\
It replaces that investor's transaction history and calculates physical holdings from it; other investors are unaffected.

Existing Purpose allocation is preserved where the evidence makes that safe:

- Unchanged holdings keep their accepted Slices exactly.\
  A single-Slice holding keeps its Purpose as its units change;\
  a fully redeemed holding has zero units.
- New holdings are initially unassigned.
- If a holding is already shared among Purposes and has new physical transactions,\
  the family must confirm a complete allocation against the new evidence,\
  even if the net unit balance happens to be unchanged.

Missing or revised prior unit transactions, inconsistent balances and unresolved ambiguity prevent publication.\
Two same-date transactions with the same amount and description can both be genuine;\
the importer preserves multiplicity rather than deduplicating by appearance.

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

After import, the family needs to know both **how much the holdings are worth at T**\
and **whether transactions from any earlier transition plan have actually occurred**. These are separate tasks.

**Valuation:** the date through which transactions were observed and the date used to value holdings\
are distinct. If T is a holiday or there is no NAV for that day,\
use the most recent published NAV on or before T.\
Never invent or interpolate a price. Market value = units × NAV.\
A review at T checks that saved values agree with the NAV and unit balances,\
and that no subsequent unit-changing transaction makes the book unsuitable for that date.\
LPS fetches NAV for active holdings; additional admitted fund history must be obtained\
separately through the same LPS helper. A source correction invalidates affected analytical evidence.

**Capital by Purpose:** LFS does not need individual folios\
or Slices to decide on a fund mix.\
The read-only `lps/purpose_capital.py` helper validates CURRENT at T\
and sums the value of accepted Positions for each declared Purpose, including zero for unfunded Purposes.\
It rejects active allocations to undeclared Purposes and invalid valuations.\
It uses the latest accepted Purpose allocation, not a reconstruction\
of how the family labelled holdings in earlier years.\
The result is computed in memory rather than stored as a second factual book.

**Reconciliation and attribution:** a proposed transition order can be executed in several parts, or not executed yet.\
Its redemptions and purchases need not arrive in order.\
Auto-link an unambiguous single source order or an event\
exactly covering a source group; otherwise require explicit REDEEM/PURCHASE evidence.\
Purchase link must match the actual CAS event, and a transaction cannot be consumed twice.\
CLOSE is human confirmation after complete redemption and verified purchase.\
If the actual purchase amount differs from the proceeds of the redemption,\
the difference is reported for human review rather than assumed to be fees, tax or surplus cash.\
Fully explained new holdings may inherit their one reviewed order-linked Purpose/Slice;\
all other ambiguous/residual holdings require a human allocation.\
Acceptance receipts record which prior allocation and actual evidence the family approved,\
so an unchanged accepted observation is not repeatedly presented for approval.\
For a transition requiring only internal reassignment of already-owned units,\
the alternate retained-acceptance mode validates the exact reviewed proposal and current facts\
before changing the Purpose allocation; the physical units and transactions remain unchanged.

### 3.3 Formation container (LFS)

```mermaid
flowchart TD
    D[("Scope, NAV history, Purpose intent and observed book<br/>[Store: data/]")]
    subgraph F["Formation [Python CLI]"]
        I["Prepare inputs at T<br/>[Python]<br/>run_input_stage, LPS purpose_capital"]
        A["FUND and TEAM<br/>[Python, NumPy, pandas]<br/>mission/team_analysis"]
        B["COMPOSITION and GLOBAL<br/>[Python process pool]<br/>composition_evidence_stage, global_composition_stage"]
        C["MISSION and trajectories<br/>[Python process pool]<br/>mission_purpose_worker, trajectory_stage"]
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

Formation answers **which fund mix is suited to each Purpose**,\
independently of where the family currently holds its money.\
It compares historical fund behaviour, not past transactions of the family.\
The process progressively narrows the choice from individual funds to one weighted mix per Purpose.

Two complementary lenses are used throughout: **Elevation** measures the growth experienced over rolling periods\
and **Protection** measures the depth and frequency of falls from previous peaks.\
A candidate can be removed if another candidate is at least as good\
on every measured dimension and strictly better on at least one.\
Neither lens predicts the future.

| Stage | Question | Production rule |
|---|---|---|
| FUND | Which individual funds are worth combining? | Start from funds admitted by the family. Measure Elevation and Protection across 40 dimensions; remove dominated candidates using Pareto comparison. Audit evidence explains the decision. |
| TEAM | Which combinations of funds behave well together? | Form every unique single-fund, two-fund and three-fund Team of FUND survivors. Compute the native collective NAV and apply the same 40-dimension comparison. |
| COMPOSITION / GLOBAL | How much should each member of a Team receive? | Test all positive weights in 5% steps (1, 19 or 171 candidates for Teams of 1, 2 or 3 funds). Store their measured behaviour (fingerprints) in working files and retain the overall non-dominated frontier across all Teams. |
| MISSION | Could the Composition support this particular goal? | For a dated goal, calculate the return required by its target, current capital and explicit monthly contribution (including zero). Require historically observed upper return at least that high, then compare Protection only. Open-ended goals skip the return requirement. Additional trajectory analysis describes past behaviour but does not remove candidates. |
| FINAL | Which remaining Composition offers the closest balance to the ideal? | Rank each metric relative to the candidates; choose the mix with the smallest combined distance from the ideal across the selected metrics. No extra elimination or human preference weights. |

For a finite Purpose, **Achievability** compares the annual return needed to reach the desired amount\
(given existing capital and monthly contributions) with the selected Composition's observed historical growth.\
It is evidence of how demanding the goal is, not a probability of success.\
Purpose Staging can improve Achievability by changing funding without selecting another Composition.

**Scientific specification** (the details below enable a maintainer to reproduce the same decisions):

- Elevation (growth): rolling compound annual growth rate (CAGR) = (end NAV / start NAV)^(1/years) − 1,\
  using the latest real observation on or before the lookback date.\
  Seven upward metrics (min, P25, median, P75, max, mean, positive-period %) at 3/5/7/10 years = 28 dimensions.
- Protection: severity = 1 − NAV / running high-water mark.\
  Twelve downward dimensions: median, P75/P90/P95/P99/max severity, and proportions of observations at or above 5/10/15/20/25/30% severity.\
  No benchmark or recovery-time lens in this gate.
- Weak Pareto dominance means A can displace B only if A is no worse\
  on every declared dimension and strictly better on at least one.\
  Otherwise both may survive; the remaining non-dominated candidates constitute the frontier.\
  Missing or non-finite evidence cannot establish dominance. Use streaming frontiers where needed,\
  without changing the scientific surface. Audit explanations come from the same comparator pass.
- **Native NAV progression is intentional:** TEAM(t) = sum of member NAV(t);\
  COMPOSITION(t) = sum of weight × member NAV(t).\
  Use the union of actual dates over common observed history, with the last known print per member.\
  Do not normalize NAVs to a common starting value. These native-price aggregates are not conventional\
  initial-capital-weighted portfolio returns and are not invariant to independently rescaling one member.\
  This is an owner-approved design, not a defect to silently correct.
- MISSION derives a finite horizon in whole years from the due date.\
  Use the longest supported analytical horizon not exceeding it (3/5/7/10 years);\
  an open-ended Purpose uses 7Y. Shorter than 3Y has no supported analytical horizon.\
  A required return solves for the goal from current capital\
  and end-of-month contributions; zero is sufficient if funding alone reaches it.\
  Achievability is qualitative observed evidence, not a likelihood or forecast.
- FINAL applies compromise programming. The ideal point (Utopia) would score best on every metric simultaneously,\
  which real candidates seldom do. Seven Elevation metrics at the selected horizon\
  and all twelve native Protection metrics form up to 19 axes (spokes).\
  Convert each metric to an average-tie percentile desirability x in [0,1],\
  reversing adverse metrics so higher is always better. Remove constant axes within the declared tolerance.\
  The gap from the ideal on an axis is regret = 1 − x.\
  Choose the minimum unweighted Euclidean distance (L2 = sqrt(sum(regret²)));\
  break ties by smallest maximum regret (L-infinity), then Composition identity.\
  The joint frontier, alternate Lp distances (1 to 10 by 0.25),\
  leave-one-spoke and deterministic bootstrap (5,000 default) examine sensitivity of that selection.\
  They are diagnostics, not additional elimination rules or forecasts.
- Exactly one fully evidenced MISSION survivor is a valid `singleton_survivor`, not an assertion of comparative robustness.\
  One varying spoke is valid (leave-one-spoke diagnostic unavailable). Multiple indistinguishable candidates/no varying dimensions,\
  incomplete selected axes or no survivors are errors, not arbitrary winners.

These scientific decisions, including metrics, weight grid, percentile semantics, tie-breaks, bootstrap and historical cutoffs,\
must change only through an explicitly agreed versioned specification and tests.

### 3.4 Purpose Staging container (LFS)

```mermaid
flowchart TB
    D[("Current FINAL, Purpose intent and observed capital<br/>[Store: data/]")]
    W[("Dated review and immutable completed turns<br/>[Store: output/]")]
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

Formation chooses the fund mix for each Purpose. Purpose Staging lets the family decide\
**how much existing capital and monthly SIP to assign to each Purpose**,\
seeing the effect on Achievability before committing. The selected FINAL, desired amount and due date stay fixed.

There are two distinct common pools: one for available capital\
and one for the recurring monthly budget. For example,\
if the family releases ₹20,000 of assigned capital and ₹1,000 of monthly SIP from one Purpose,\
those resources become available to allocate to other Purposes.\
They may also declare new lump-sum money and new monthly contributions.\
The family chooses percentages of the available pools in each review turn; no Purpose is automatically prioritised.

Both pools conserve resources separately:

- Staged capital + capital pool = initial displayed capital + prospective lump sum.
- Staged monthly SIP + SIP pool = initial budget + prospective monthly SIP.

A new-money amount entered on a subsequent turn replaces the earlier cumulative commitment;\
it is not automatically added a second time.\
Acquisitions in a turn share the available pool once.\
Rounding to paise is deterministic and retains the total.\
After every turn, Achievability is recalculated against the revised capital and SIP,\
using the same FINAL. Completed turns remain in the current working history;\
changes of mind are handled through another release/acquisition turn.

Only when the family approves the allocation and both pools are empty\
can it COMMIT the funding decision.\
Until then, the review is working state, not an instruction to LTS.\
`reviewed_capital.json` preserves exact TARGET amounts with the LPS valuation residual policy, source hashes,\
revision, commitment totals and `COMMITTED` status. A PREPARING or stale publication cannot authorize LTS.\
A review with no changes preserves the exact observed capital;\
a fully released Purpose has zero committed capital. The Purpose CSV holds goal details,\
while reviewed capital stores the approved funding. The actual LPS book remains unchanged.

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

LTS turns the family's funding decisions into a practical transition from CURRENT to TARGET.\
It is not a second fund selection process.\
Its first question is what existing holdings can be reused,\
rather than assuming the family must sell everything and buy the FINAL funds again.

For planning, all existing holdings are considered as a common family pool\
(even if previously assigned to other Purposes). Existing chosen holdings and restricted lots are retained first.\
LTS can propose assigning a Slice to another Purpose without selling the physical units.\
The retain-and-cascade process absorbs necessary retained surplus or restrictions by adjusting the **immediate** funded allocation\
while preserving each committed Purpose budget, recording the reasons for differences from FINAL.\
Remaining gaps are funded through proposed redemption proceeds and additional capital in proportion to those gaps.\
Actual units/value are conserved; expected additional money is not treated as units already held.

**Which units can be sold?** LTS derives purchase lots from actual transactions within each physical holding.\
FIFO (first in, first out) means its oldest available units are considered sold first.\
The implemented lot model restricts Equity Linked Savings Scheme (ELSS)\
units before the third acquisition anniversary and non-ELSS equity through 365 days\
(the latter is a family policy, not a statutory prohibition).\
Do not skip restrictions when the production ledger is missing or inconsistent.

**Who holds the proposed allocation?** Retained holdings keep their Investor/Folio/ISIN;\
the existing-money cascade attempts balanced investor exposure without moving retained ownership.\
Separate new lump sums and monthly commitments follow the family 50:50 investor policy to paise precision;\
monthly SIP uses the original FINAL weights,\
independent of immediate cascade adjustments. A new investment reuses a folio only\
if dedicated to the same Investor/Purpose/ISIN and remains compatible with planned attribution.\
Otherwise the plan uses a placeholder, `NEW_FOLIO_<INVESTOR>_<PURPOSE>_<ISIN_SUFFIX>`, until an actual folio is observed.\
This preserves Purpose-specific acquisition chronology and avoids unnecessary physical trades.

**Can the proposed purchases be made, and what tax might arise?**\
Purchase preflight uses dated human-verified scheme/plan/channel minimums and increments for initial, subsequent and monthly purchases.\
It reports unknown/infeasible amounts and feasible nearby alternatives without rounding or reallocating the approved plan silently.\
Recheck actual proceeds and constraints at execution. LTS saves the structured tax estimate durably\
for the family's tax planning even after working files are cleared.\
This estimate currently uses fixed FY 2026–27 labels and assumptions;\
it is neither actual tax liability nor verification of the law for a subsequent year.

**When does the plan become reality?** LTS publishes proposals, not trades or actual holdings.\
For fully retained allocations, LPS can accept the reviewed manifest\
against current source evidence and update the internal earmarks.\
For changes involving external purchases or redemptions, later CAS establishes the actual units;\
verified order linkage or explicit human attribution completes the cycle.\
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

**Key:** solid arrows = operator requests/execution; dashed = results and evidence.\
Each request is a separate command reading shared local files. The first annual run begins\
after preservation of the previous durable record and clearance of completed working files.\
Review turns, intermediate evidence and restart files stay available throughout that run.\
The later CAS observations may occur between annual formation reviews;\
they do not automatically trigger a new Formation.

When a Purpose is fulfilled (e.g. Education fees have been paid),\
LPS observes any actual redemptions first. The family then reallocates its remaining capital and freed monthly SIP through the common pools.\
The Purpose can be removed only after no active Position belongs to it\
and its monthly commitment has been resolved. Retirement can receive the excess\
if the family wishes; there is no automatic priority or redistribution.

## 5. Persistence and recovery

Files have different lifetimes based on what they represent.\
Original evidence, factual records, accepted decisions and proposed transitions must remain available across annual cycles.\
Intermediate calculations and review working state support only the current run.\
The family versions durable outcomes privately.

| Location | Lifetime and authority |
|---|---|
| `input/` | Original private CAS evidence; never commit it or passwords. |
| `data/nav/` | Durable observed historical NAVs, not a disposable calculation cache. |
| `data/lps/` | Durable factual Transactions/Positions, reviewer scope/constraints, transition manifest and settlement mapping. `attribution_acceptances/` is private durable evidence (Git-ignored). |
| `data/lfs/` | Purpose intent, current FINAL archive, reviewed capital and manifest (currently contains run metadata plus publication provenance). These are durable decisions/hand-off evidence. |
| `data/lts/` | Durable reviewed materialized slices, cascade explanation, execution playbook, separate optional investment and monthly plans, tax estimate and manifest. |
| `output/` | Transient fingerprints, stage/frontier CSVs, per-Purpose evidence, audit/logs, `.runtime`, checkpoints, local review inputs and turn history. |

The Historical Snapshot is the family's way of preserving the completed review in private version history,\
not another application or ledger. Clear the completed `output/` tree (including hidden files)\
**only before the first CAS import of the next fresh annual sequence**, never between applications,\
review turns or retries. A private copy of completed working evidence is optional.

**Restart after interruption:** Formation can be computationally expensive,\
so completed valid calculations can be reused within the same run.\
Each Composition is computed in an isolated worker job.\
Its completion marker is published only after its evidence;\
on restart, truncated or incompatible work must be recomputed.\
Preserve checkpoint seams and deterministic equality across worker counts.\
Cheap Purpose capital projections are recomputed in memory; no redundant snapshot file.\
Changed date, normalized NAV universe or history invalidates reuse.\
MISSION and trajectory digests bind stable Purpose inputs, excluding runtime metadata.\
FINAL checkpoints bind date/horizon, survivor and fingerprint bytes, bootstrap options and output hashes.\
Whole-family FINAL publication binds current source evidence and local FINAL/Achievability hashes;\
partial research cannot authorize annual staging. The full family publication drops closed Purpose rows.

Atomic single-file publishing (shared `core/persistence.py`) and completion-marker-last ordering do not make multi-file publication atomic.\
Only one operator/writer at a time. A changed or stale review must be regenerated, not bypassed.\
Prior order lineage cannot be overwritten with a differing nonempty proposal\
until deliberately archived/retired; exact replay preserves execution evidence.

**Known boundaries and limitations:**

- CAS and staging multi-file crash recovery require coherent backup/manual recovery.\
  Reusable workspace input identity is not a content inventory of every intermediate sidecar.
- Partial aggregate cross-order redemptions or combined purchases can be ambiguous; require explicit reconciliation.\
  There is no automatic cash ledger, historical Purpose attribution reconstruction, restore-by-turn or closure optimizer.
- Purchase rules are human-maintained and cover amount constraints only.\
  Current tax-law correctness, exit costs, bank proceeds, AMC acceptance and full family performance\
  are not established by the model or CI. Do not invent missing facts.
- LPS/LFS/LTS remain separate responsibility boundaries; introduce neither a new framework\
  nor wider schemas just to reduce file count.\
  Add complexity only for a proven functional or operational need.

## 6. Verification

A maintainer can verify the implemented contracts using `python -m pytest -q` from the repository root.\
Component tests cover scientific calculations, evidence validation, allocation, persistence and reconciliation;\
system scenarios exercise complete annual and subsequent observation flows.\
System acceptance uses isolated synthetic workspaces and actual CLI processes, with synthetic NAVs\
and normalized CAS events; it neither copies real family data nor submits trades.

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
| SYS-23 | Remove closed Purpose only after allocation is resolved; new FINAL excludes it; old committed review cannot authorize a new plan. |
| SYS-24 | Delete prior completed output including hidden files before next CAS; all durable file hashes survive, next annual cycle and closure succeed without restoring output. |

System scenario sources: [annual lifecycle](../python/tests/system/test_annual_lifecycle.py), [comparative/recovery](../python/tests/system/test_comparative_recovery.py), [factual safety](../python/tests/system/test_factual_safety.py), [annual continuity](../python/tests/system/test_annual_continuity.py).\
Controlled write/interruption tests are not simulations of every OS/storage failure.\
Actual PDF parsing, external connectivity and actual family correctness remain operational checks.

Optional performance baseline, only when needed:

```bash
python -m pip install -e ".[test]" psutil
python python/tests/system/benchmark_lfs.py --report /tmp/lfs-benchmark.json
```

Measures cold one-/two-worker, warm full and MISSION resume time, sampled process-tree RSS and disk footprint,\
with identical scientific output checks and zero new fingerprints in the warm full run.\
Small synthetic cases are not a real-family capacity promise;\
summed process memory may count shared pages more than once.\
Measure actual private workloads before optimizing. Any failure is a finding,\
not a reason to revise an expected financial result just to make CI green.

---

Release history and superseded engineering proposals remain in Git, not in this live architecture.
