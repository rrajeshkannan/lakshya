# Lakshya — Architecture

Lakshya is a family-specific investment-engineering system for a deliberate annual review. It separates observed facts, scientific formation, human funding decisions and feasible transition. It is not a trading platform or a generic optimizer.

This is the design reference. For an annual operator, start with the [Annual Runbook](Lakshya_Annual_Runbook.md).

## 1. System context — C4 Level 1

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

**Key:** dark blue = person; blue = Lakshya; grey = external system or source. Arrows show labelled information/control flow. CAS = Consolidated Account Statement; AMC = asset management company; NAV = net asset value.

The family decides what matters, accepts Purpose attribution and funding, and performs external transactions. Lakshya never places trades. New authoritative evidence, not a previous plan, establishes the next factual book.

## 2. Containers — C4 Level 2

One local, file-based Python application ecosystem. The five command-line applications run as separate invocations in the three bounded contexts; they do not call each other over a service bus or API. A container here means an application or logical filesystem data store, not a Docker container.

```mermaid
flowchart TB
    H["Family operator<br/>[Person]"]
    S["CAS provider<br/>[External system]"]
    N["mfapi.in<br/>[External system]"]
    subgraph L["Lakshya [Software system]"]
        direction TB
        Q[("Source PDFs<br/>[File store]<br/>input/")]
        I["LPS: CAS import<br/>[Python CLI]<br/>Observe units"]
        O["LPS: Observation<br/>[Python CLI]<br/>Value and reconcile"]
        A["LFS: Formation<br/>[Python CLI]<br/>Select FINAL"]
        V["LFS: Purpose Staging<br/>[Python CLI]<br/>Commit funding"]
        X["LTS: Transition<br/>[Python CLI]<br/>Propose orders"]
        D[("Durable outcomes<br/>[CSV, JSON, TXT]<br/>data/")]
        W[("Transient evidence<br/>[CSV, JSON, logs]<br/>output/")]
    end
    S -->|PDF via operator| Q
    Q -->|Source PDF| I
    H -->|Shell: import| I
    H -->|Shell: observe| O
    H -->|Shell: form| A
    H -->|Shell: review| V
    H -->|Shell: plan| X
    N -->|HTTPS: NAV JSON| O
    I -->|Factual book| D
    O -->|NAV, book, receipts| D
    A -->|Inputs and FINAL| D
    V -->|Intent and funding| D
    X -->|CURRENT, TARGET, plans| D
    A -->|Evidence, checkpoints| W
    V -->|Evidence and turns| W
    X -->|Review state check| W
    classDef cli fill:#1168bd,stroke:#0b4f91,color:#fff
    classDef store fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef person fill:#08427b,stroke:#052e56,color:#fff
    classDef external fill:#e2e8f0,stroke:#64748b,color:#172554
    class I,O,A,V,X cli
    class Q,D,W store
    class H person
    class S,N external
    style L fill:#f8fafc,stroke:#64748b,color:#172554
```

**Key:** dark blue = person, blue = Python CLI application container, grey = external system, cylinders = local filesystem data-store containers, enclosing box = software system boundary. Shell/HTTPS/folder labels identify communication; arrows from CLI to a store represent file-based dependencies (reads/writes). `core` is a shared Python library loaded in-process by the applications, not a service.

| Bounded context | Native question | Entrypoints |
|---|---|---|
| LPS (Lakshya Position System) | What capital do we actually have? | `lps.cas_import.runner`, `lps.runner` |
| LFS (Lakshya Formation System) | What investment formation should we have? | `lfs.runner`, `lfs.review_runner` |
| LTS (Lakshya Transition System) | How do we move from CURRENT to TARGET? | `lts.runner` |

The dependencies are not merely LPS → LFS → LTS: LTS consumes independent evidence from **both** LPS and LFS.

### Domain model and cross-context contracts

| Concept | Meaning and ownership |
|---|---|
| Transaction (LPS) | Factual investment event, with its original evidence and multiplicity. Transactions establish physical units; never infer a purchase from a plan. |
| Physical holding (LPS) | Investor + Folio + ISIN (fund identifier). This is the physical FIFO lot boundary. |
| Position (LPS) | Investor + Folio + ISIN + Slice; Slice is a virtual Purpose-bearing portion of a physical holding. The opening book is `slice-1`. All Slices conserve the observed holding's units. |
| Purpose (family / LFS intent) | Goal name, due date, desired target and monthly commitment. Capital is derived from LPS, not entered as a second factual field. |
| Fund / Team / Composition (LFS) | Fund identity; a Team of 1–3 Funds; a Composition is a Team with complete positive weights totalling 100%. Fingerprints describe observed analytical behaviour, not holdings. |
| CURRENT / TARGET | Economic CURRENT is the valued factual book at T. TARGET is committed Purpose capital × frozen FINAL weights. Neither is a new Position entity. |
| Transition Order (LTS, reconciled by LPS) | Non-authoritative intention with an order ID, source/target holding identities, target Purpose and planned redemption units. Each leg may yield zero to many observed Transactions. |
| Promotion / reconciliation (LPS) | Evidence establishes units; human acceptance establishes attribution. A proposal's NEW folio marker is never an actual folio. |

Exactly one Purpose per accepted Position. One Purpose may have zero, one or many Positions. Unassigned observations are visible exceptions, not established Purpose allocations. A physical holding can contain several accepted Positions without a sale/rebuy. There is no Portfolio dimension, duplicate CURRENT wrapper, invented Transaction concept or generic Action entity.

| Contract | Producer → consumer | Minimum semantic surface |
|---|---|---|
| C1 Formation Evidence | LPS → LFS | Admitted fund identities and normalized NAV histories through T; validated current capital by Purpose for MISSION. No Position/lot details or transition mechanics enter the scientific analysis. |
| C2 Transition Evidence | LPS → LTS | Full observed Positions, relevant Transactions, valuation and accepted attribution; fund classifications and reviewed constraints required for transition. No analytical fingerprints. |
| C3 Formation Intent | LFS → LTS | Purpose → exact committed TARGET capital, selected Composition and complete recurring budget; current reviewed provenance. No investor/folio/tax assignments. |
| C4 Transition Proposal | LTS → human | Proposed retained/redeemed slices, orders, new-money and SIP plans, constraints and estimated tax consequences. Never execution authority. |
| C5 Reconciliation / Promotion | Human + new sources → LPS | Explicit accepted retained allocation or verified actual execution and accepted observed attribution. Preserve order/evidence lineage; never manufacture physical facts. |

## 3. Components — C4 Level 3

The following views zoom into the five CLI containers. Components are Python modules or cohesive module groups. **Key:** light-blue rectangles = components, grey cylinders = supporting data-store containers, grey rectangles = external systems, enclosing box = CLI container boundary. Relationships are in-process calls/data flow unless a store or external source is involved.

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

The importer validates parser warnings and printed unit balances, replaces only the named investor's full-history Transactions and derives units. It preserves exact unchanged shared Slices, carries single-Slice attribution forward, zeroes a fully liquidated holding, and marks a new holding unassigned. New physical events on a still-shared holding require an evidence-bound complete human allocation, even when net units are unchanged. Missing/revised prior unit transactions, inconsistent physical balances and unresolved ambiguity fail before publication. Equal date/amount/description does not imply duplicate transactions; multiplicity and running balances matter.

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

**Time and evidence:** transaction-through date and valuation-as-of date are distinct. NAV is sparse, observed only; choose the latest actual print on or before T, without interpolation or fabricated holidays. Market value = units × NAV. A review at T validates persisted values, exact physical units against Transactions and no later unit-bearing events. LPS fetches NAV for active holdings; additional admitted fund history must be obtained separately through the same LPS helper. A source correction invalidates affected analytical evidence.

The read-only `lps/purpose_capital.py` projection is also callable in-process by LFS: validates CURRENT at T and returns exact capital by Purpose, completing absent declared Purposes with zero. Reject undeclared active allocations and invalid valuations. It uses the latest accepted attribution, not a historical attribution replay. No intermediate Position or capital-as-of CSV.

**Attribution settlement:** an order can have interleaved, partial redemptions and purchases. Auto-link an unambiguous single source order or an event exactly covering a source group; otherwise require explicit REDEEM/PURCHASE evidence. Purchase link must match the actual CAS event, and a transaction cannot be consumed twice. CLOSE is human confirmation after complete redemption and verified purchase. The recorded monetary difference is surfaced, not silently assigned a cause. Fully explained new holdings may inherit their one reviewed order-linked Purpose/Slice; all other ambiguous/residual holdings require a human allocation. Receipts bind prior allocation and observed evidence; exact accepted observations are not repeatedly prompted.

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

Formation introduces information only when a stage earns the need for it.

| Stage | Question | Production rule |
|---|---|---|
| FUND | How did each fund behave? | Human admission precedes scientific pruning. Calculate intrinsic Elevation and Protection; 40D weak Pareto gate. No durable Fund fingerprint is needed; audit is explanatory only. |
| TEAM | How do Funds behave collectively? | Deterministic singleton, pair, trio population of FUND survivors. Form native collective NAV first, then the same 40D gate. |
| COMPOSITION / GLOBAL | Where does capital sit within a Team? | Positive 5% weight partitions: 1, 19, 171 candidates for one, two, three Funds respectively. Persist identity/weights, native trajectory evidence, full/compact fingerprints; 40D GLOBAL non-dominated frontier. |
| MISSION | Can a Composition serve a particular Purpose? | For a finite goal (target, due date and explicit monthly amount, including zero), require observed upper return at least the required annual return; then Protection-only Pareto frontier. Open-ended goals skip the finite-return gate. Trajectory observation describes evidence; it never eliminates survivors. |
| FINAL | Which qualified Composition is the best practical compromise? | Population-relative desirability and minimum unweighted L2 distance from Utopia. No further elimination or human preference weights. |

**Scientific contract (do not change in a refactor):**

- Elevation: rolling CAGR = (end NAV / start NAV)^(1/years) − 1, using the latest real observation on or before the lookback date. Seven upward metrics (min, P25, median, P75, max, mean, positive-period %) at 3/5/7/10 years = 28 dimensions.
- Protection: severity = 1 − NAV / running high-water mark. Twelve downward dimensions: median, P75/P90/P95/P99/max severity, and proportions of observations at or above 5/10/15/20/25/30% severity. No benchmark or recovery-time lens in this gate.
- Weak Pareto dominance requires no worse on every declared dimension and strictly better on at least one. Missing or non-finite evidence cannot establish dominance. Use streaming frontiers where needed, without changing the scientific surface. Audit explanations come from the same comparator pass.
- **Native NAV progression is intentional:** TEAM(t) = sum of member NAV(t); COMPOSITION(t) = sum of weight × member NAV(t). Use the union of actual dates over common observed history, with the last known print per member. Do not normalize NAVs to a common starting value. These native-price aggregates are not conventional initial-capital-weighted portfolio returns and are not invariant to independently rescaling one member. This is an owner-approved design, not a defect to silently correct.
- MISSION derives a finite horizon in whole years from the due date. Use the longest supported analytical horizon not exceeding it (3/5/7/10 years); an open-ended Purpose uses 7Y. Shorter than 3Y has no supported analytical horizon. A required return solves for the goal from current capital and end-of-month contributions; zero is sufficient if funding alone reaches it. Achievability is qualitative observed evidence, not a likelihood or forecast.
- FINAL uses seven Elevation spokes at the selected horizon and all twelve native Protection spokes. Average-tie percentile coordinates (reverse adverse spokes) give desirability x in [0,1]. Remove constant axes within the declared tolerance. Regret = 1 − x; the winner minimizes sqrt(sum(regret²)), with L-infinity then Composition identity as deterministic secondary ordering. L-infinity measures worst regret; joint frontier, Lp sweep (1 to 10 by 0.25), leave-one-spoke and deterministic bootstrap (5,000 default) are diagnostics, not kill thresholds or forecasts.
- Exactly one fully evidenced MISSION survivor is a valid `singleton_survivor`, not an assertion of comparative robustness. One varying spoke is valid (leave-one-spoke diagnostic unavailable). Multiple indistinguishable candidates/no varying dimensions, incomplete selected axes or no survivors are errors, not arbitrary winners.

These scientific decisions, including metrics, weight grid, percentile semantics, tie-breaks, bootstrap and historical cutoffs, must change only through an explicitly agreed versioned specification and tests.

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

Formation and funding are separate decisions. FINAL, desired target and due date are frozen during staging. The human controls capital and SIP reductions, pool acquisition percentages and declared additional commitments. No hidden Purpose ranking. Both pools conserve resources separately:

- Staged capital + capital pool = initial displayed capital + prospective lump sum.
- Staged monthly SIP + SIP pool = initial budget + prospective monthly SIP.

Additional flags are revised cumulative commitments. Acquisitions share the available pool once per turn; paise precision and deterministic cumulative rounding prevent a created/dropped amount. Achievability is recomputed, not FINAL. A completed turn is preserved; use a compensating turn to reverse it, not an automatic restore mechanism.

COMMIT requires empty pools and explicit approval. `reviewed_capital.json` preserves exact TARGET amounts with the LPS valuation residual policy, source hashes, revision, commitment totals and `COMMITTED` status. A PREPARING or stale publication cannot authorize LTS. No-op review preserves exact observed amounts, and a fully released Purpose has zero capital. The Purpose CSV remains intent-only. LPS is not mutated.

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

The annual existing book is one family pool irrespective of its previous Slice attribution. Existing chosen holdings and restricted lots are retained first, including cross-Purpose internal reattribution. Retain-and-cascade adjusts **immediate** funded weights to absorb retained surplus/restrictions while preserving exact reviewed Purpose budgets; it records why, rather than replacing FINAL. Remaining gaps are funded through redemption proceeds and additional capital in proportion to those gaps. Actual units/value are conserved; prospective money has no invented units.

FIFO is derived from factual transactions within a physical holding. The implemented lot model restricts ELSS before the third acquisition anniversary and non-ELSS equity through 365 days (the latter is a family policy, not a statutory prohibition). Do not skip restrictions when the production ledger is missing or inconsistent.

Retained holdings keep their Investor/Folio/ISIN; the existing-money cascade attempts balanced investor exposure without moving retained ownership. Separate new lump sums and monthly commitments follow the family 50:50 investor policy to paise precision; monthly SIP uses the original FINAL weights, independent of immediate cascade adjustments. A new investment reuses a folio only if dedicated to the same Investor/Purpose/ISIN and remains compatible with planned attribution. Otherwise use `NEW_FOLIO_<INVESTOR>_<PURPOSE>_<ISIN_SUFFIX>`. This preserves Purpose-specific acquisition chronology and avoids unnecessary physical trades.

Purchase preflight uses dated human-verified scheme/plan/channel minimums and increments for initial, subsequent and monthly purchases. It reports unknown/infeasible amounts and feasible nearby alternatives without rounding or reallocating the approved plan silently. Recheck actual proceeds and constraints at execution. Tax preflight is a durable estimate, currently implemented with fixed FY 2026–27 labels and assumptions; it is not actual tax liability or proof of current rules.

LTS never executes orders, creates factual folios, invents cash, changes LPS Transactions/Positions or runs a second formation optimizer. Retained acceptance belongs to LPS and binds the full reviewed manifest to current sources before promotion. After subsequent external trades, CAS establishes real units, and verified order linkage or explicit human attribution completes the cycle.

## 4. Dynamic view — one annual review and subsequent observations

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

**Key:** solid arrows = operator requests/execution; dashed = results and evidence. There is no implicit service-to-service execution; requests are separate CLI invocations reading shared filesystem state from Level 2. A clean annual sequence begins only after preservation of the previous durable record. During it, review and retry state remains available.

On Purpose fulfilment, external consumption is observed first. Remaining corpus and monthly commitments are deliberately redistributed through the existing review and attribution mechanisms. Remove the Purpose only after no active attribution remains and its SIP is resolved. Retirement may be the family-selected absorbing Purpose; Lakshya does not choose priorities or automate goal closure.

## 5. Persistence and recovery contracts

| Location | Lifetime and authority |
|---|---|
| `input/` | Original private CAS evidence; never commit it or passwords. |
| `data/nav/` | Durable observed historical NAVs, not a disposable calculation cache. |
| `data/lps/` | Durable factual Transactions/Positions, reviewer scope/constraints, transition manifest and settlement mapping. `attribution_acceptances/` is private durable evidence (Git-ignored). |
| `data/lfs/` | Purpose intent, current FINAL archive, reviewed capital and manifest (currently contains run metadata plus publication provenance). These are durable decisions/hand-off evidence. |
| `data/lts/` | Durable reviewed materialized slices, cascade explanation, execution playbook, separate optional investment and monthly plans, tax estimate and manifest. |
| `output/` | Transient fingerprints, stage/frontier CSVs, per-Purpose evidence, audit/logs, `.runtime`, checkpoints, local review inputs and turn history. |

The family versions durable outcomes in private history. A Historical Snapshot is a human archival boundary, not a new runner or transaction ledger. Clear the completed `output/` tree (including hidden files) only before the first CAS import of the next fresh annual sequence. A private copy of completed transient evidence is optional. Preserve unfinished work through the current sequence.

**Recover expensive work, not transient history forever.** Per-composition computation uses isolated worker jobs, publishes evidence before completion, and reuses valid work on same-input restart. Preserve checkpoint seams and deterministic equality across worker counts. Cheap Purpose capital projections are recomputed in memory; no redundant snapshot file. Changed date, normalized NAV universe or history invalidates reuse. MISSION and trajectory digests bind stable Purpose inputs, excluding runtime metadata. FINAL checkpoints bind date/horizon, survivor and fingerprint bytes, bootstrap options and output hashes. Whole-family FINAL publication binds current source evidence and local FINAL/Achievability hashes; partial research cannot authorize annual staging. The full family publication drops closed Purpose rows.

Atomic single-file publishing (shared `core/persistence.py`) and completion-marker-last ordering do not make multi-file publication atomic. Only one operator/writer at a time. A changed or stale review must be regenerated, not bypassed. Prior order lineage cannot be overwritten with a differing nonempty proposal until deliberately archived/retired; exact replay preserves execution evidence.

Explicit limitations, not proposed features:

- CAS and staging multi-file crash recovery require coherent backup/manual recovery. Reusable workspace input identity is not a content inventory of every intermediate sidecar.
- Partial aggregate cross-order redemptions or combined purchases can be ambiguous; require explicit reconciliation. There is no automatic cash ledger, historical Purpose attribution reconstruction, restore-by-turn or closure optimizer.
- Purchase rules are human-maintained and cover amount constraints only. Current tax-law correctness, exit costs, bank proceeds, AMC acceptance and full family performance are not established by the model or CI. Do not invent missing facts.
- LPS/LFS/LTS remain separate responsibility boundaries; introduce neither a new framework nor wider schemas just to reduce file count. Add complexity only for a proven functional or operational need.

## 6. Verification contract

Run `python -m pytest -q` from the repository root. Component tests cover scientific calculations, evidence validation, allocation, persistence and reconciliation. System acceptance uses isolated synthetic workspaces and actual CLI processes, with synthetic NAVs and normalized CAS events; it neither copies real family data nor submits trades.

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

System scenario sources: [annual lifecycle](../python/tests/system/test_annual_lifecycle.py), [comparative/recovery](../python/tests/system/test_comparative_recovery.py), [factual safety](../python/tests/system/test_factual_safety.py), [annual continuity](../python/tests/system/test_annual_continuity.py). Controlled write/interruption tests are not simulations of every OS/storage failure. Actual PDF parsing, external connectivity and actual family correctness remain operational checks.

Optional performance baseline, only when needed:

```bash
python -m pip install -e ".[test]" psutil
python python/tests/system/benchmark_lfs.py --report /tmp/lfs-benchmark.json
```

Measures cold one-/two-worker, warm full and MISSION resume time, sampled process-tree RSS and disk footprint, with identical scientific output checks and zero new fingerprints in the warm full run. Small synthetic cases are not a real-family capacity promise; summed process memory may count shared pages more than once. Measure actual private workloads before optimizing. Any failure is a finding, not a reason to revise an expected financial result just to make CI green.

---

Documentation approach: [C4 model](https://c4model.com/) by Simon Brown (context, containers, selective component views and dynamic collaboration). Mermaid keeps the diagrams versioned alongside the code without a separate modelling service. A Level 4 class/code inventory is omitted intentionally; the linked source modules and tests are the maintainable detail. Release history and superseded engineering proposals remain in Git, not in this live architecture.
