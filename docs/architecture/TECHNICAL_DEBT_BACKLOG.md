# Engineering debt register

Updated against main after PR #19 and the increment 11 consolidation proposal.
The 2026-09-26 removal of obsolete CLI wrappers is historical, not proof that
all present-day engineering debt was cleared.

## Stable operational commands

- `python -m lps.cas_import.runner ... --as-of YYYY-MM-DD`
- `python -m lps.runner --as-of YYYY-MM-DD`
- `python -m lfs.runner --as-of YYYY-MM-DD`
- `python -m lfs.review_runner init|review|turn|commit --as-of YYYY-MM-DD ...`
- `python -m lts.runner --as-of YYYY-MM-DD`

Retained acceptance and reconciliation use the same LPS runners. Human reviews
and versioned facts remain authoritative; the software does not execute trades.

## Correctness consolidation (11)

| Item | Disposition |
|---|---|
| MAT-001 | Native NAV aggregation is intentional; do not normalize or replace it. |
| MAT-002 | Reject non-finite NAV and Purpose inputs; non-finite comparator evidence cannot establish dominance/observed achievability. |
| MAT-003 | Singleton remains valid; one informative spoke supports the normal comparison without leave-one-spoke diagnostic. Multiple indistinguishable candidates still require a policy decision, not an arbitrary winner. |
| FUN-001/003 | Reviewed capital and zero-Position Purposes resolved by earlier increments. |
| FUN-002 | No historical Purpose attribution or historical Position reconstruction; latest accepted attribution, current valuation at T. |
| FUN-004 | Order lineage, duplicate evidence safeguards and explicit archival remain; move replacement check before LTS artifact writes. |
| FUN-007 | Human maintains dated scheme rules. Not an automation gap. No automatic amount reallocation or fund selection. |
| CACHE-001 | Bind analytical workspace to as-of and exact normalized NAV histories, reject mismatched or old unbound workspace. |
| CACHE-002 | FINAL checkpoint binds date, horizon, survivor list, fingerprint bytes, bootstrap options and all published FINAL outputs. |
| C3-001 | Whole-family FINAL publication binds archive, MISSION inputs and local Achievability/FINAL checkpoint evidence. Partial research cannot authorize annual staging; full-family archive drops inactive/closed Purposes. |
| MONEY-001 | Cumulative family paise allocation before split avoids negative final line under permitted precision residual; retain investor totals and intended economic gaps. |
| LOCK-001 | Missing production transaction ledger fails closed rather than skipping lot locks. |
| FACT-001 | SYS-17 exposed planning from a partially published CAS book; validate exact physical Position/Transaction totals and reject later unit events at the LTS boundary before lot calculation. CAS pair recovery remains a separate limitation. |

## Retained limitations (explicit)

- Single-operator access and private backup remain required. Atomic individual file replacement is not a multi-file transaction; CAS two-file and staging multi-file crash recovery need a narrowly justified protocol (ENG-006). Do not bypass consistency guards.
- Aggregate/partial cross-order redemption linkage and combined purchases are exceptions requiring explicit reconciliation. No unsupported automatic cash ledger or historical attribution reconstruction.
- A cache workspace input marker is not a cryptographic content inventory of every intermediate fingerprint/sidecar. Review same-input corrupt-but-valid artifact handling, compact/full fingerprint consistency and GLOBAL-to-MISSION dependency validation independently.
- Production family run and measured performance comparison remain release acceptance work. Synthetic CI cannot establish actual family financial correctness.

## Simplification (12)

See [consolidation design](engineering_consolidation.md). Preserve stage seams,
restart evidence, process-pool worker safety, scientific outputs, and user
review. Eliminate redundant work, duplicate rules and unused compatibility
paths only after dependency and regression evidence.
