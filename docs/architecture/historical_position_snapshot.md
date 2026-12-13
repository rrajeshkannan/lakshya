# LPS Purpose-capital observation at T

## Contract (supersedes the former LFS Position snapshot)

LPS owns factual NAV and transaction evidence, accepted Position identities and valuation. LFS supplies the human-selected observation date T, not a Position reconstruction algorithm.

```text
LPS: Transactions through T + accepted attribution + NAV at T
                       |
                       v
            Purpose -> observed capital
                       |
LFS: human intent + horizon + monthly plan -> MISSION Achievability
```

LPS exposes a read-only, on-demand `observe_purpose_capital(T, ...)` contract. It verifies the existing physical book against the full transaction ledger, reconstructs physical units through T, preserves unambiguous accepted Slices, values them with NAV at or before T, and aggregates exact Decimal amounts by Purpose. It does not modify the authoritative book or create attribution. Active unattributed holdings block the observation. LFS supplies zero capital for declared Purposes with no Positions.

The existing single-primary-Slice historical path carries current accepted attribution when no known later acceptance contradicts it; this is not evidence of the historical effective date. Requests preceding known acceptance boundaries, or historical shared holdings with subsequent unit movements, stop rather than guess. For an older boundary, use the corresponding archived LPS evidence. Full effective-dated attribution replay remains a separate debt.

## Checkpoint and resume

The LFS runner checkpoints only the capital projection at `output/audits/purpose_capital_as_of_<YYYY-MM-DD>.csv` (purpose, capital). Its completion marker binds date, contract version, source Positions, Transactions, NAV and known attribution receipt hashes, and output bytes. MISSION provenance incorporates the exact capital checkpoint and marker plus Purpose intent. GLOBAL fingerprint/frontier inputs do not change. FINAL receives the same Purpose inputs from the MISSION run, not a second current-book capital projection.

The old `positions_as_of_<date>.csv` is legacy historical output and is no longer produced or consumed by the production LFS runner. Existing evidence can be retained. No extra CLI step is needed.

LTS independently receives full accepted Position and transaction evidence directly from LPS, and reviewed formation intent from LFS. LFS is not an intermediary for LTS factual inputs.

The following dated appendix is preserved as historical implementation evidence, not a description of the current contract.

---

# Appendix — Current Implementation Status and Transition Boundary

**Status date:** 2026-09-26  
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

The current validation evidence includes:

- **696 lots** and **34 Position summaries**;
- **602 available** lots and **94 locked** lots;
- no negative lot balances in the validated result;
- six balanced Purpose reports; and
- numerical reconciliation within floating-point tolerance.

The 2026-09-26 clean run reconciles. The artifacts are a human review plan, not permission to execute transactions.

## Design invariants retained

The implementation must continue to preserve the following:

1. Position identity is `Investor + Folio + ISIN`.
2. Ownership and Purpose attribution remain explicit.
3. `transaction_through_date` and `valuation_as_of_date` remain separate.
4. Source facts and analytical interpretation remain distinguishable.
5. Locked holdings are explicit and are not silently treated as available.
6. Unknown facts remain unknown.
7. Materialization is a review artifact, not execution permission.
8. LTS is constrained transition analysis, not a second portfolio optimizer.
9. Source anomalies are classified rather than silently deduplicated or discarded.

## Closed gaps

The 2026-09-26 clean run, with LPS, LFS, and LTS sharing as-of **2026-09-06**, closed the previously open implementation gaps:

1. Materialization is wired into `python -m lts.runner`. The runner writes `data/lts/materialized_transition_slices.csv` together with the mappings, purpose reports, availability files, and `manifest.json`.
2. Every FINAL-selected fund is funded at its Composition weight. `RETAIN` is the same-Purpose, same-ISIN overlap. A selected fund that the Purpose does not already hold is an `INVEST`, not a missing retain.
3. Position market value, the LFS position snapshot, availability, purpose reports, mappings, slices, and the manifest agree at **₹15,233,131.3171967**. The earlier ₹27,420.24 gap was a NAV-date split: positions had been priced at the 8 Sep print while availability used the 6 Sep as-of print (4 Sep). One shared as-of removes it.
4. The same-day Parag Parikh rows on folio `11002746` / `INF879O01027` are two real purchases. Their running balances step up by the purchased units, and the bank debits match. They are not copies to delete. A repeated zero-unit IFSC note does not change units. Same date, amount, and description are not enough to call two rows duplicates when the running balance differs. Do not silently drop rows.
5. The clean run reproduced the artifact set: 34 active positions, 696 lots (602 available, 94 locked), 46 mappings, 46 slices, and six balanced Purpose reports.

LTS artifacts remain a human review plan. They do not execute transactions and they do not mutate LPS.


## Snapshot implications for transition evidence

A historical snapshot that is used alongside transition analysis should preserve or reference:

- the source and transaction-through boundary;
- the valuation-as-of boundary;
- Position identity;
- accepted Purpose attribution;
- locked versus available interpretation;
- unresolved source anomalies; and
- the status of any transition artifact as proposed, reviewed, or promoted.

The snapshot remains historical memory. It must not be used as a substitute for fresh source evidence when establishing the family's current factual Positions.
