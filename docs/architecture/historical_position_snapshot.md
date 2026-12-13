# LPS Purpose-capital projection for annual review

## Contract (supersedes the former LFS Position snapshot)

LPS owns current established Positions, accepted Slices, Transactions and NAV evidence. LFS uses the analytical observation date T for NAV statistics and Purpose horizon. For the normal annual exercise, the current LPS book must also be valued at T; this prevents inconsistent capital between LFS and LTS.

```text
Latest established LPS Positions (accepted attribution)
              |
              v
Validate current units against Transactions and NAV/value at T
              |
              v
Aggregate already-valued capital by Purpose
              |
              v
LFS MISSION Achievability + human intent
```

The existing LPS capital aggregator is date-agnostic. The read-only `observe_purpose_capital` wrapper validates the current book's balances, confirms that the persisted NAV and values equal the applicable NAV and values at T, then calls the existing aggregator. It refuses later unit-bearing Transactions or stale valuation rather than building a second book. Run the normal LPS valuation step first. No historical unit reconstruction, historical Purpose attribution, or effective-dated replay is required. Latest accepted attribution always applies. The date check concerns physical/valuation consistency, not attribution history.

## Checkpoints

LFS consumes the capital projection in memory. Its existing `data/lfs/manifest.json` records the stable `purpose_inputs` section: contract version, review date, Purpose-intent hash, exact observed capital by Purpose (decimal strings; absent declared Purposes are zero), and LPS Position, Transaction and NAV evidence hashes. MISSION and trajectory preparation use the same deterministic digest of this section. Run IDs, timestamps and status updates do not affect the digest. A restart recomputes the cheap projection; changed inputs invalidate MISSION without invalidating independent GLOBAL evidence. A stale `--resume-from mission` requires `--resume-from global`; FINAL checks the MISSION checkpoint. Neither `positions_as_of_<date>.csv` nor `purpose_capital_as_of_<date>.csv` is generated or consumed. FINAL uses the same prepared Purpose inputs. FUND/TEAM/COMPOSITION/GLOBAL remain independent of existing holdings. LTS receives the full current Position book directly from LPS.

Historical analytical NAV cutoffs are not historical portfolio backtests. A full annual formation/transition exercise uses a common current observation boundary. An arbitrary older NAV cutoff with newer physical Transactions is not a valid current review boundary. Existing historical artifacts can be retained for audit; no authoritative LPS data is removed.

The dated appendix below is historical implementation evidence, not the current contract.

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
