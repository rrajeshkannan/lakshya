# Increment 12 — systemic simplification

Reviewed independently of increment 11, against main after PR #19.
Keep the scientific decisions unchanged; use PR #20 first for correctness.
The following changes reduce repeated responsibility and work, not analytical
dimensions, candidate search, evidence or human authority.

## Responsibility follows purpose

FUND Elevation and Protection belong to LFS because their purpose is
Formation into Compositions. CORE supplies the shared mathematics. LPS
owns factual NAV acquisition and persistence; independent LPS and LFS
runners communicate through the persisted NAV histories in data/nav/.
Transient evidence reuse is entirely inside the LFS invocation, never
shared memory across subsystem runners.

## Evidence flow

- FUND comparator values are computed once per admitted Fund. The shared
  CORE frontier primitive records the first valid dominance witness during
  its original comparison pass. LFS formats that witness as the existing
  audit CSV and log, without a second metric calculation or dominance search.
  The redundant standalone audit calculation is removed. Audit is paperwork,
  an explanatory by-product of formation, not another scientific stage.
  No extra Fund fingerprint or persisted data is introduced. The audit
  cannot change survivors.
- LPS owns physical identity (Investor/Folio/ISIN), exact observed unit totals
  and conservation checks. CAS, capital observation, settlement and
  attribution consume that common validation. Purpose-bearing Slice identity
  remains distinct; no historical attribution reconstruction.
- A single object-level Decimal Purpose capital projection feeds LFS and LTS.
  The CSV adapter consumes canonical LPS rows, and the loaded book is reused
  rather than reread for the projection. Inactive holdings contribute no
  wealth. Unassigned observations are not silently assigned. Legacy
  canonical primary-slice CSV remains readable.
- One NAV observation per ISIN per valuation invocation, shared by all
  associated Slices and investors. The source date and units-times-NAV
  calculation are unchanged. Canonical NAV normalization is shared by
  evidence creation/update and LFS consumption.
- Canonical Transaction evidence serialization and hash belong to the
  Transaction module. Attribution no longer imports the settlement
  implementation merely to identify a Transaction. Serialized evidence IDs
  and exact decimal strings remain unchanged.

## Durability

Small shared atomic single-file publisher in CORE: sibling temporary,
fsync, replace and cleanup. Migrated Position and Transaction CSVs, NAV
evidence, composition fingerprints/evidence, stage CSVs, transition
settlement manifest and execution playbook. Existing CSV and JSON formats
and completion-marker-last ordering preserved. No new intermediate
artifacts or runtime service. The primitive does not imply pair-wide
atomicity or concurrent writer coordination.

## What stays deliberately separate

Retain existing stage seams, compact/full fingerprint representations,
process-pool worker entry points and completion markers. The expensive
pipeline is designed around isolated work units, partial failure and
restart. Do not collapse its callback wiring without measured full-run and
restart equivalence. Keep compatibility entry points still used by
consumers, rather than rename them merely to reduce file count. Other
atomic writers (including new correctness-publication helpers), common
Purpose-date parsing and more shared funding-rounding machinery can migrate
in small changes with contract tests. No automatic AMC rule collection,
cross-line allocation, cash engine or execution service. Pair-wide CAS and
staging crash recovery remain outstanding engineering debt.

Regression evidence: assert one FUND measurement per admitted ISIN,
identical dominance comparison traces with and without audit, unchanged
survivor/audit rows (including ties and missing evidence), one NAV read per active ISIN, exact
physical/Purpose totals, and preservation of old bytes on failed
single-file writes. Run existing scientific, restart, replay, funding and
attribution suite. Actual family workflow, performance measurements and
combined integration after both PRs merge remain acceptance work.

The two consolidation PRs have independent main-based branches; review and
merge 11 first, then validate 12 against updated main before merge. Do not
delete their branches until merged. Do not infer portfolio execution
readiness from CI.
