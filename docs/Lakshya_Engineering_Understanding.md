# Lakshya — Engineering understanding and design rationale

**Record date:** 2026-12-13  
**Source baseline:** [Production v1.0.0, fe2daac](https://github.com/rrajeshkannan/lakshya/tree/fe2daacb4ad6dc6c68d64677abd66209bc5c457d)  
**Status:** Design rationale recovered during the post-production engineering review; owner-confirmed decisions are distinguished from proposed changes and open investigations.

This companion explains *why* Lakshya works as it does. It does not supersede the [Domain Model](Lakshya_Domain_Model.md), [Architecture](Lakshya_Architecture.md), [Pipeline Sequence](Lakshya_Pipeline_Sequence.md), or [HowTo](Lakshya_HowTo.md). Actual release evidence belongs in [Current Status](Lakshya_Current_Status.md). Preserve this rationale when changing implementation; do not infer that every current behaviour is necessarily intended.

## 1. A closed-loop system, not merely a portfolio optimizer

Lakshya separates knowledge and authority. LPS observes, LFS forms, LTS transitions. A bounded context exposes the knowledge its consumer earns the need for, rather than everything its producer knows. The human establishes Purpose intent, approves proposals and executes outside the system.

```mermaid
flowchart TD
    H["Human: intent and acceptance"]
    E["External evidence: CAS / NAV"]
    P["LPS: factual Positions and Transactions"]
    F["LFS: analytical formation"]
    T["LTS: constrained transition"]
    X["External execution"]
    E --> P
    H -->|"Accepted attribution"| P
    P -->|"C1: Formation evidence + later Purpose capital"| F
    P -->|"C2: Transition evidence"| T
    H -->|"Purpose intent and review"| F
    F -->|"C3: Formation intent"| T
    T -->|"C4: Non-authoritative proposal"| H
    H --> X
    X -->|"New source evidence"| E
    H -->|"C5: Reconciliation / promotion"| P
```

A physical holding is Investor + Folio + ISIN; an established Position adds Slice. Transactions and valuations are factual evidence, whereas accepted Purpose attribution is human authority. LTS proposals do not establish actual ownership, tax facts or folio identities.

## 2. The analytical chain: introduce information only when earned

```mermaid
flowchart TD
    A["Human-admitted Funds and historical NAV"]
    B["FUND: intrinsic Elevation and Protection"]
    C["TEAM: singleton / twin / trio collective trajectories"]
    D["COMPOSITION: positive 5% weight grid; global frontier"]
    E["MISSION: Purpose requirement and Protection frontier"]
    F["FINAL: compromise programming"]
    G["Purpose Staging: human review and conservation"]
    H["Historical persistence and TARGET intent"]
    A --> B --> C --> D --> E --> F --> G --> H
    P["LPS factual Purpose capital"] --> E
    I["Human target, horizon, monthly plan"] --> E
```

| Stage | Question | Method |
|---|---|---|
| FUND | How has each Fund behaved intrinsically? | Rolling CAGR (3, 5, 7, 10 years; seven comparison metrics per horizon) and 12 drawdown severity dimensions; conservative Pareto gate |
| TEAM | What combinations merit further examination? | Common observation period; native collective NAV; 40-dimensional frontier |
| COMPOSITION | Which explicit weight combinations survive? | Positive 5% simplex; 1 / 19 / 171 allocations for singleton / twin / trio; persisted fingerprints; global frontier |
| MISSION | Can this historical behavioural terrain serve a Purpose? | Required annual return versus historical upper return, then Protection-only Pareto comparison; open-ended Purposes use a 7-year horizon |
| FINAL | Which qualified candidate is the best practical compromise? | Population-relative desirability, Utopia, primary L2 distance and robustness diagnostics |
| Purpose Staging | What changes does the human accept? | Separate capital and monthly SIP pools; iterative releases and acquisitions; explicit commit |

### Owner-confirmed decision AD-001: preserve native NAV progression

At FUND, each Fund is analyzed on its own historical progression; no benchmark or common starting NAV is imposed. Rolling CAGR uses the most recent observation on or before the requested lookback date. Protection is relative to that Fund's own running high-water mark.

At TEAM, the current model sums members' native NAVs. At COMPOSITION, it sums native NAVs multiplied by the declared weights. Both align on the common period of observed history, using the last known observation on or before each timeline date. Normalizing NAV data means validating dates, ordering and numeric values, not rebasing price levels.

The owner explicitly reconfirmed on 2026-12-13 that native progression and existing aggregation are intentional, established through prior analytical exploration. Do not introduce a common-baseline rebasing factor or alter these equations as a routine refactor.

Precision note: an individual Fund's return and drawdown ratios are invariant to a constant rescaling of its NAV; the native-NAV aggregate generally is not invariant to independently rescaling one constituent. Native-NAV weighted trajectories are not identical to a conventional initial-capital-weighted buy-and-hold return calculation. This is an acknowledged property of the chosen analytical representation, not authority to change it. MAT-001 is closed as a design decision; any different economic interpretation would require a separately agreed analytical specification and full downstream impact assessment.

Source: [rolling returns](../python/core/rolling_returns.py), [Protection](../python/core/drawdown_severity.py), [TEAM timeline](../python/lfs/mission/team_analysis/collective_timeline.py), [COMPOSITION timeline](../python/lfs/mission/team_analysis/composition_timeline.py), [TEAM tests](../python/tests/lfs/test_collective_timeline.py).

### Pareto dominance: preserve incomplete knowledge

For each declared dimension the candidate must be no worse than the alternative, and strictly better in at least one. Missing evidence (represented by None) blocks dominance. No subjective scoring weights are introduced. FUND uses a complete candidate-set comparison; TEAM and COMPOSITION use streaming accumulation to reduce memory. Non-finite-value handling remains a separate review item.

## 3. Compromise programming — the central decision fulcrum

FINAL operates only on MISSION survivors. It does not recreate the upstream gates. It uses seven Elevation dimensions at the longest supported horizon not beyond the Purpose horizon, and twelve native Protection dimensions. Coordinates are relative to the survivor population; reverse the direction of adverse metrics and remove non-informative constant axes. The primary rule is minimum unweighted L2 distance to the Utopia Point, with deterministic secondary ordering. L-infinity measures worst-spoke regret; the joint frontier, Lp sweep, leave-one-spoke analysis and deterministic bootstrap are diagnostic, not additional elimination gates or forecasts.

```mermaid
flowchart LR
    A["MISSION survivors"] --> B["7 Elevation + 12 Protection axes"]
    B --> C["Population-relative desirability"]
    C --> D["Remove zero-variance axes"]
    D --> E["Regret = 1 - desirability"]
    E --> F["Primary L2 ordering"]
    E --> G["L-infinity / Lp / spoke / bootstrap diagnostics"]
    F --> H["Selected formation"]
    G -. "Explain robustness" .-> H
```

A required return within historical observed terrain is not a probability of goal success, and bootstrap win frequency is not a forecast of future returns.

**Owner-confirmed decision AD-002 (2026-12-13):** A sole MISSION survivor is the trivial FINAL selection. It must not fail merely because a comparison population of one has zero informative spokes. Report an explicit singleton status and distinguish absent comparative diagnostics from a numerical zero or a claim of robust superiority. Existing evidence validation remains intact. Multiple indistinguishable candidates are a different case requiring separate review.

Source: [FINAL implementation](../python/lfs/final/compromise_programming.py).

## 4. Resilience is essential complexity

**Owner-confirmed direction AD-003 (2026-12-13):** Meaningful decomposition should be extended wherever justified, not reversed simply to reduce file count. The central motivations are checkpoint provenance and recovery semantics, parallel computation, and shared as-of integrity. Observability, deterministic identity, worker serialization, independent failure isolation and resource efficiency support these central properties.

```mermaid
flowchart LR
    A["Compute independent evidence"] --> B["Persist output"]
    B --> C["Publish completion marker with provenance"]
    C --> D{"Validate inputs, as-of and output"}
    D -->|"Valid"| E["Consume or reuse"]
    D -->|"Missing / invalid"| A
```

Composition evidence is expensive. A restart must reuse only valid evidence and recompute invalid or missing work. A cache index is not the authority for evidence validity. Stage extraction must preserve process-pool safety, checkpoint semantics and forensic logs. An explicit runtime context may simplify wiring if it demonstrably preserves these invariants; do not introduce a generic framework without evidence.

Source: [decomposition history](architecture/resilient_pipeline_decomposition.md), [completion markers](../python/lfs/mission/stage_checkpoint.py), [resilient pipeline](../python/lfs/mission/resilient_pipeline.py).

## 5. FUN-001: approved capital must reach TARGET

**Confirmed static trace at the source baseline.** No production run or personal financial data is needed to expose the gap.

1. The staging adapter seeds working capital from valued LPS Positions, rounded to cents for the review workspace.
2. Each review turn releases and reallocates capital and SIP independently; the staged value participates in recalculated achievability.
3. Commit requires both pools to be empty. It writes only name, due, desired and monthly_plan to the authoritative intent file; approved staged value survives in the dated output workspace but is not a durable input consumed by LTS.
4. The annual historical snapshot is a human Git persistence boundary, not a bridge that transforms staged capital into TARGET.
5. LTS reads the intent file, FINAL summary and validated CURRENT Positions. Its formation-intent builder derives target_capital again from factual LPS Position attribution. Consequently the committed SIP changes are preserved, but a capital redistribution has no direct effect on TARGET capital.
6. The allocation cascade checks that total target capital equals total current supply; it cannot recover the omitted human decision.

```mermaid
flowchart TD
    A["LPS current: A=100, B=100"] --> B["Stage: release 20 from A; acquire 20 in B"]
    B --> C["Commit: A=80, B=120 in workspace"]
    C --> D["Authoritative intent: no capital field"]
    D --> E["LTS reads LPS capital again"]
    A --> E
    E --> F["Current implementation TARGET: A=100, B=100"]
    C -. "Missing approved target-capital contract" .-> G["Intended TARGET: A=80, B=120"]
```

Illustrative units only. A proposed correction must keep LPS factual Position attribution unchanged until source evidence and human acceptance establish the actual transition. The existing intent-only Purpose file should not gain a second factual capital field.

### Correction implemented in the FUN-001 review increment

Extend C3 Formation Intent with a durable, explicit reviewed target-capital allocation (or exact reallocation deltas). Bind it to the as-of, committed staging revision, source Position evidence, committed intent and selected FINAL evidence. Keep economic CURRENT and reviewed TARGET capital separate in the LTS builder. Validate purpose coverage, finite/nonnegative amounts, total capital conservation, and provenance; do not silently fall back to the old allocation if a committed allocation is missing or stale. Define a deliberate legacy/no-redistribution path for existing production archives. Use Decimal and an explicit residual policy so cent-rounded staging values reconcile with exact LPS valuation rather than causing false conservation failures. The target artifact must survive clearing output and must not automatically update LPS.

The existing selected FINAL formation remains unchanged during review. Recomputed achievability is reviewer evidence; commit remains the human acceptance gate and does not silently rerun selection. The new regression covers reviewed transfer into cascade slices; subsequent reconciliation and promotion remain a separate lifecycle review.

Acceptance scenarios: unchanged allocation; nonzero capital transfer with unchanged SIP; SIP-only adjustment; fully funded zero-capital Purpose where allowed; stale/missing/corrupted provenance; rounding residual; uncommitted staging; restart and idempotence; locked holdings; preservation of factual LPS files; and full production regression.

Sources: [staging adapter](../python/lfs/purpose_staging/purpose_staging_adapter.py), [staging](../python/lfs/purpose_staging/staging.py), [HowTo](Lakshya_HowTo.md), [formation intent](../python/lts/formation_intent.py), [LTS runner](../python/lts/runner.py), [cascade](../python/lts/allocation_cascade.py).

## 6. Review discipline and remaining questions

The baseline CI recorded 409 passing tests on 2026-10-01. Tests establish observed contracts, not the completeness of the domain specification. No local production run has been performed during this review.

| ID | Status / question |
|---|---|
| MAT-001 | Closed by owner decision AD-001; preserve native NAV aggregation |
| MAT-002 | Review non-finite values in dominance and NAV validation |
| MAT-003 | Owner-approved singleton correction; separately examine one-spoke and multi-candidate zero-variance cases |
| FUN-001 | Implemented durable reviewed-capital handoff; see regression tests and release validation |
| FUN-002 | Resolved by AD-017/018 and PR #16: latest accepted attribution; no historical reconstruction |
| FUN-003 | Zero-Position Purpose: sparse observed capital projected onto active intent, zero only for absent holdings; resolved in PR #13 |
| FUN-004 | Review replacement of an outstanding transition manifest and replay/reconciliation boundaries |
| ENG-001 | Preserve resilience-led decomposition; assess dependency wiring and extend decomposition selectively |
| ENG-002 | Review repeated Purpose-capital aggregation |
| ENG-003 | Review duplicate FUND audit calculation |
| ENG-004 | Review legacy NAV compatibility boundary |
| ENG-005/006 | Review repeated atomic writers and multi-file commit consistency |
| DOC | Separate stable rationale from release-specific validation, stale paths and duplicated historical appendices |

The engineering objective is to preserve intent, challenge implementation, and eliminate unnecessary complexity. Do not treat smaller source size, fewer files or fewer tests as independent measures of success.

### FUN-001 implementation record

The new `data/lfs/reviewed_capital.json` publication preserves the reviewed capital in cents and exact reconciled TARGET allocation, along with the as-of, revision and Position, intent and FINAL hashes. LTS validates this input before constructing formation intent. No-op reviews preserve exact CURRENT amounts; transfers carry each Purpose's sub-cent valuation remainder, and a fully released Purpose receives exactly zero. Cumulative cent-rounded acquisitions conserve the staging pool. A PREPARING publication blocks LTS after an interrupted commit; recovery is deliberate, not automatic. Legacy archives require an explicit CLI opt-in if the publication is absent. Stale publications never fall back. Existing FINAL winners and lot-lock/cascade rules are unchanged. Later promotion of retained Purpose attribution and transition-manifest lifecycle remain separate investigations.

## 7. Owner-confirmed decisions for subsequent increments (2026-12-13)

These decisions extend the rationale without claiming the planned features are implemented.

| Decision | Intent |
|---|---|
| AD-004–006 | Freeze FINAL during staging; human alone chooses relative Purpose funding priorities; show the consequences of every completed turn. |
| AD-007–009 | Admit explicitly declared additional lump-sum and monthly resources via existing common pools, including zero; new funding is intent, not LPS wealth. LTS should produce separate existing-portfolio transition, additional lump-sum and future SIP plans. |
| AD-010/011 | Both new lump-sum and monthly SIP investments follow 50:50 funding between Amma and Appanna. Prefer Purpose-dedicated folios for new investments; use proposal placeholders for not-yet-established folios. |
| AD-012–014 | Annual allocation treats the existing family book as one kitty without historic Slice constraints. Between annual reviews preserve accepted Slices; promote purely internal reattribution by explicit human acceptance, with observed physical units unchanged. Ambiguous subsequent physical evidence requires human reconciliation. |
| AD-015 | Preserve turn history and reverse decisions through ordinary compensating release/acquisition turns. No automatic restore command: annual manual effort is preferable to additional complexity. |

### Increment register

- [x] 01 — Systemic knowledge and singleton FINAL (PR #8).
- [x] 02 — Reviewer experience, immutable turns, comparisons and annual operator runbook (PR #10).
- [x] 03 — Reviewed existing-capital handoff (PR #9 merged).
- [x] 04 — Additional resource introduction and accounting (PR #11 merged).
- [x] 05 — New lump-sum investment line items with prospective folio identities (PR #12 merged).
- [x] 05a — FUN-003 zero-Position Purpose (PR #13 merged).
- [x] 06 — Monthly SIP line items with Purpose-dedicated folios and 50:50 Investor funding (PR #14 merged).
- [x] 07 — Retained Slice attribution promotion (PR #15 merged).
- [x] 08 — Preserve accepted Slices through routine CAS imports (PR #16 merged).
- [x] 09 — Physical settlement lifecycle and replay safety (PR #17 merged).
- [x] 10 — Human reconciliation of ambiguous observations (PR #18 merged).
- [ ] 11 — Remaining technical and functional debts in section 6.
- [ ] 12 — Resilience-led decomposition and simplification.

Preserve the full turn history privately as described in the operator runbook. Each increment must update the applicable techno-functional contracts and the annual operating procedure. The runbook must not promise future functionality as current behaviour.

### Increment 04 — prospective additional funding

The existing pools accept revised cumulative commitments through optional turn flags. Omission retains the commitment; zero is valid. Reduction requires available released resources. Both budgets reconcile at paise precision, and cumulative commitments and ledger changes survive in immutable turn history. Reviewed-capital schema v2 adds the prospective amounts and baseline SIP; v1 remains readable as a no-extra-capital contract. Staging schema 4 requires old sessions to be privately archived before reinitialization. Achievability uses the revised capital and SIP; FINAL stays frozen. At increment 04, positive additional capital blocked LTS until the separate investment plan was implemented in increment 05. No LPS facts or existing cascade mechanics are changed.

### Increment 05 — prospective lump-sum investment plan

Use the existing cascade against the full reviewed TARGET. Place real chosen and locked holdings first; allocate the remaining gaps once, then apportion their funding proportionally between redemption proceeds and additional money. No synthetic holdings or units enter the cascade. The separate prospective amount-based plan is 50:50 per economic line between Amma and Appanna, reconciled in paise with a possible one-paisa difference in the family split. Reuse a dedicated current folio only when the target allocation remains compatible; otherwise use the established prospective folio marker. Exact planning value and execution rounding are separately visible. Existing slices conserve physical supply; exact combined allocations conserve CURRENT plus the new commitment. The new plan remains outside the LPS redemption manifest until actual-purchase reconciliation is implemented. Monthly SIP planning is the next independent increment.

### Increment 05a — zero-Position Purpose

A declared active Purpose need not own an observed Position. At the consumer boundary complete the sparse observed capital map with zero for absent Purpose names, and reject extra observed Purpose names so closure cannot silently discard wealth. Inactive zero-unit evidence contributes nothing; invalid active attributed valuation remains an error. FINAL qualification is unchanged. A positive target without capital or SIP has no finite required return and must be funded before formation. LTS can plan a zero-capital Purpose and an empty observed book without synthetic units. The formation universe still needs valid analytical evidence.

### AD-016 — Purpose fulfilment and closure (owner-confirmed; future work)

A fulfilled Purpose can be closed by the human. Actual consumption is established from external evidence; remaining physical wealth and historical Transactions are preserved. Release the residual capital (and any freed monthly commitment, if applicable) to the existing common pool, distribute to active Purposes through human review, and use Retirement as the final human-designated absorbing Purpose when no other Purpose needs the surplus. Do not silently discard existing allocations on intent deletion. Preserve accepted historical attribution. Investigate closure with increment 07–10 lifecycle and reconciliation; no automatic closure or priority algorithm in 05a.

### Increment 06 — recurring monthly investment plan

LTS consumes the complete committed monthly_plan per Purpose (not the additional delta) and the frozen FINAL weights, independent of the immediate portfolio cascade adjustments. Reuse the amount-based investment row and dedicated-folio/Slice destination resolver introduced in increment 05. A Purpose with no current or TARGET capital remains eligible for a positive monthly budget. Paise rounding preserves each Purpose total and the family-wide 50:50 Amma/Appanna split within one paisa. The plan uses the same prospective destination as any matching additional lump-sum instruction and never creates factual holdings or mandates. Monthly plan output and manifest totals are separate from CURRENT/ immediate TARGET and redemption orders. Legacy CURRENT-only replay does not claim a reviewed monthly plan. Actual SIP mandate comparison and purchase reconciliation remain human/ future lifecycle work. Closure surplus and freed SIP are allocated explicitly through the common pools; Retirement is the human-selected final recipient, not an automatic rule.

### Increment 07 — explicit retained attribution acceptance

LTS manifest v10 binds source bytes and review artifact hashes. The human accepts the exact manifest digest via the LPS runner before physical execution. Verify observed transaction-derived units and valuation, then promote fully retained physical holdings to their reviewed Slice attribution; do not promote holdings with positive pending redemption portions until their residual attribution is resolved. Archive the before/after Position books and accepted proposal privately before atomic Position replacement. No Transaction or purchase placeholder becomes factual through this operation. Same acceptance can be retried against its before/after hash; later changed evidence requires reconciliation. Routine CAS preservation remains increment 08. Exclusive single-operator access is required.

### FUN-007 — fund-specific purchase amount constraints (owner requested)

- [x] 06a — Validate executable lump-sum and monthly SIP amounts against each scheme/plan's applicable minimums and permitted amount increments/multiples (including initial versus subsequent purchase where applicable). Source and date the constraints; do not assume universal values. Apply to all prospective purchase paths including reinvestment. Preserve committed Purpose and family funding and 50:50 policy where feasible; surface residuals/infeasible allocations for explicit human review instead of silently changing FINAL or inventing money. Human-maintained rules and advisory residuals are the agreed contract (PR #19 merged); no automated rule discovery.

### Increment 08 — preserve accepted Slices during routine observation

Compare full-history unit-bearing transaction multisets per physical holding; do not infer unchanged attribution merely from equal net units. Unchanged shared holdings retain exact Slice IDs, units and Purposes; single-Slice holdings carry the existing attribution; full liquidation zeroes all old slices; newly observed holdings remain unassigned until acceptance. Missing/revised prior evidence, disagreement between the existing ledger and Position units, and ambiguous changed shared holdings fail before either file is replaced. Stage both CSVs before individual atomic replacement; pair-wide crash recovery remains ENG debt. LPS owns the read-only on-demand Purpose-capital observation at T. LFS consumes the capital projection in memory and records the exact inputs and source hashes in the existing LFS manifest. MISSION and trajectory preparation share its stable digest, and FINAL uses the same prepared Purpose inputs. Neither intermediate as-of CSV is written or read. LTS continues to consume the full Position book directly from LPS. Historical Purpose attribution replay is explicitly out of scope. A current review validates physical units and valuation alignment at T. Increment 08 temporarily blocked unsafe settlement mutations in production. Increment 09 replaces the legacy reconciler entirely.

**AD-017 — LPS to LFS capital projection (agreed during PR #16 review).** Keep C1 as a purpose-built projection rather than an intermediate Position ledger. LPS validates the latest established book against current transaction totals and applicable NAV at T, then uses the existing capital aggregator. LFS receives only capital by Purpose for Achievability. No historical unit reconstruction or effective-dated attribution. The C2 LPS-to-LTS and C3 LFS-to-LTS contracts remain independent. FUND/TEAM/COMPOSITION/GLOBAL are unchanged. Latest accepted attribution is used; historical Purpose attribution is not a requirement.

**AD-018 — avoid redundant intermediate persistence (agreed during PR #16 review).** `data/` is the human-controlled versioned persistence boundary (respect private-data exclusions); `output/` is local derived evidence and restart state. Keep expensive reusable fingerprints, frontiers and results, not cheap duplicated projections. Recompute current Purpose capital in memory at startup and record exact amounts and provenance in the existing manifest. Stable input digests exclude runtime metadata and are shared by MISSION validation, workers and trajectory preparation. Old MISSION checkpoints using the previous contract must be recomputed from valid GLOBAL evidence.

### Increment 09 — evidence-backed physical settlement

One order_id represents an economic intention with zero to many redemption and zero to many purchase Transactions. Both legs can occur in tranches on separate dates and interleave. Expose the same ID in the execution playbook and manifest. The existing human mapping gains optional leg (REDEEM, PURCHASE or CLOSE); repeated order IDs are expected, duplicate evidence is rejected. CAS exclusively establishes physical units. Verify current physical totals and stored transaction lineage. Auto-match cumulative redemption for a single unambiguous open source order, or one event exactly covering the remaining source group; when partial execution makes several source orders plausible, explicitly map each redemption. A shared full-group event is conserved across its order allocations; recorded monetary amounts are allocated by units, not observed separate receipts. Verify each mapped purchase against actual target Investor/ISIN/Folio, units, date and recorded amount. Target Purpose follows the order, no re-entry. Human CLOSE requires all planned source units redeemed and verified purchase evidence; no automatic closure from one purchase. Surface cumulative amount difference without guessing tax, load, cash residual or other cause. A genuine difference does not block explicit closure. No physical or attribution writes; increment 10 promotes accepted target attribution and handles changed shared holdings, split aggregate/combined transaction linkage and other ambiguity. Existing legacy statuses without evidence require review. Exact manifest replay preserves prior claims; differing nonempty manifest must be privately archived by the human before replacement.

### Increment 10 — observed attribution acceptance

CAS changed shared-holding exceptions expose a full-allocation review bound to prior Slice allocation and the incoming full unit-bearing evidence. No factual replacement until the human supplies a valid conserving allocation. LPS uses verified order-linked purchases to automatically establish an unassigned holding only when its entire unit history and units are explained by one intended Slice/Purpose. Previously accepted allocations are not silently overwritten by old orders. Unknown/conflicting attribution, residual source holdings and explicitly selected holdings use one evidence-bound local review format; positive unique canonical Slices and declared unique Purposes must conserve observed units. Value remains units times the existing common observed NAV. Archive before/after accepted Position books privately; recognize exact prior reviewed allocation/evidence on replay. No new Transaction, cash ledger or automated Purpose closure. Human uses observed consumption and accepted residual allocation, releases SIP and removes a closed Purpose only after active attribution is gone. Combined cross-order purchases, partial aggregate order allocations and automated exact residual-proposal promotion remain bounded follow-up work; the explicit allocation path is usable now.

### Increment 06a — dated scheme purchase preflight

Use a small separate reviewer-maintained ISIN/kind rule table, `data/lps/purchase_constraints.csv`, with minimum, increment, explicit ZERO/MINIMUM increment basis, verification date, optional expiry and source/channel. Header-only until verified; missing or out-of-date evidence is not approval. LTS checks all positive additional-capital, SIP and reinvestment paths and keeps source hash and exact checks in its existing manifest. For uncertain first-versus-later purchases, show alternative rule contexts; do not add them as multiple funding obligations. Reinvestment is a planning estimate; actual net cash and current rules must be checked at each execution tranche. Existing runner's check-investment mode validates an explicit amount and date. Preserve the economic proposal and 50:50 policy exactly; report nearest permitted amounts and residuals without silent rounding/reallocation or changing FINAL. Non-authoritative proposal publication remains available for review even if checks fail. Human resolves infeasible amounts; a constrained allocator and other AMC eligibility/availability/maximum/mandate constraints are not implemented. No fabricated actual rules or financial data changes.

### Increment 11 — correctness consolidation

See [live debt register](architecture/TECHNICAL_DEBT_BACKLOG.md). Non-finite evidence cannot establish dominance; one informative FINAL spoke supports valid comparative geometry without the undefined leave-one-spoke diagnostic. Preserve native NAV, singleton and multiple indistinguishable-candidate policies. Bind reusable analytical workspace to exact cutoff NAV universe and as-of; same-input restart is preserved, changed/legacy unbound inputs require operator archival and a full run. FINAL v3 binds all consumed fingerprints and outputs, horizon/date and bootstrap settings. Whole-family FINAL publication binds current LPS evidence, intent and archive/achievability hashes; staging rejects stale or partial publications. A whole-family archive replaces closed Purpose rows. Correct paise split boundary, fail closed when production ledger missing, check outstanding orders before overwriting LTS artifacts. Remaining debt is explicit, including multi-file crash recovery and stronger intermediate fingerprint/sidecar validation. Manual scheme-rule collection is intentional, not debt.
