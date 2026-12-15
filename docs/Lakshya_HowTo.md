# Lakshya — How To Run

This is the practical operating guide for a Lakshya annual review. `docs/Lakshya_Architecture.md` defines the contracts; `docs/Lakshya_Pipeline_Sequence.md` defines execution and persistence boundaries.

**Operating guide:** Annual review workflow, maintained with each engineering increment. Production v1.0.0 (2026-09-30) is the historical validation baseline, not the date to use for the next annual review.

The three-system mental model is:

```text
LPS — observe actual capital
LFS — form the reviewed architecture
LTS — transition CURRENT → TARGET
```

Follow the annual review in order. This is an operator's runbook, not an unattended batch script. Every manual checkpoint is a deliberate human gate.

## Annual sequence at a glance

```mermaid
flowchart TD
    A["Choose as-of; back up; inspect pending transitions"] --> B["CAS import: Amma, then Appanna"]
    B --> C["LPS valuation and reconciliation review"]
    C --> D["Check economic CURRENT, scope and Purpose intent"]
    D --> E["LFS: FUND through FINAL"]
    E --> F["Inspect all FINAL decisions"]
    F --> G["Purpose Staging INIT"]
    G --> H["Inspect whole-family review"]
    H --> I{"Satisfied and both pools zero?"}
    I -->|"No"| J["Edit next-turn input"]
    J --> K["TURN: recalculate and preserve history"]
    K --> H
    I -->|"Yes"| L["Explicit COMMIT"]
    L --> M["Review and archive annual state"]
    M --> N["LTS: generate proposal"]
    N --> O["Review holdings, slices, tax and orders"]
    O --> P["Human acceptance / external execution"]
    P --> Q["Subsequent observation and reconciliation"]
    Q --> R["Inspect exceptions; resolve with human where needed"]
```

Use one agreed date for the annual analytical exercise. Examples below use a shell variable (Bash/zsh); substitute the actual date before running anything. Run one command at a time, inspect its results and follow the corresponding section.

```bash
AS_OF=YYYY-MM-DD  # replace with the actual annual observation date
# After preparing each full-history CAS file under input/:
python -m lps.cas_import.runner input/Amma_CAS_<range>.pdf --investor Amma --as-of "$AS_OF"
python -m lps.cas_import.runner input/Appanna_CAS_<range>.pdf --investor Appanna --as-of "$AS_OF"
python -m lps.runner --as-of "$AS_OF"
python -m lfs.runner --as-of "$AS_OF"
python -m lfs.review_runner init --as-of "$AS_OF"
# Human review loop: edit the generated simulation_input_latest.csv before each turn.
python -m lfs.review_runner turn --as-of "$AS_OF" --input "output/purpose_staging/$AS_OF/simulation_input_latest.csv"
# Repeat the preceding turn only after reviewing results and editing a new input.
# To inspect/resume presentation without applying another financial turn:
python -m lfs.review_runner review --as-of "$AS_OF"
# Only when the human is satisfied and both pools are reconciled:
python -m lfs.review_runner commit --as-of "$AS_OF"
# Review and persist the intended annual state (section 10).
# Confirm the reviewed-capital publication is COMMITTED before proceeding to LTS.
python -m lts.runner --as-of "$AS_OF"
```

Replace the entire example filename (including <range>) with the actual filename; angle-bracket placeholders are not shell arguments. The five runner entry points remain the same; the review runner has multiple subcommands and may be called many times.

**Current capability boundary:** The reviewer-workflow increment supplies snapshots and comparisons. FUN-001 carries committed existing capital to LTS through `data/lfs/reviewed_capital.json`. The installed code must include both increments for this combined workflow. Additional funding commitments are supported in staging. Additional lump-sum investment planning is available in LTS. Fund-level monthly SIP planning is available in LTS. Fully retained attribution acceptance and safe preservation of accepted Slices across routine CAS imports are available. Evidence-backed physical settlement is available. Observed attribution review and normal-path order-linked purchase promotion are available; combined/partial cross-order allocations still require deliberate resolution. Consult the engineering understanding document and merged release state before proceeding with those operations.

---

# 1. Before you start

Run commands from the repository root:

```bash
cd /path/to/lakshya
python -m pip install -e ".[test]"
```

Before the annual exercise:

1. Confirm the intended reviewed code revision with `git status --short` and `git log -1 --oneline`. Resolve unrelated changes before operating on the family book.
2. Use Python 3.14 or later as required by pyproject.toml; run `python -m pytest python/tests/` and stop on unexpected failures.
3. Create a private backup of the complete `data/` directory, the prior dated staging workspace and original statements, outside disposable output. Record the code revision and observation date. Do not publish family statements, passwords or unreviewed personal records.
4. Inspect any existing `data/lps/transition_manifest.json` and settlement mapping. Do not create a new manifest over unresolved orders or stale settlement rows. Existing manifest replacement/reconciliation has known lifecycle limitations; resolve with the human before proceeding.
5. Select one annual valuation date. The CAS import `--as-of` does **not** filter transactions; it rejects later transaction dates. Use full-history statements matching the intended annual observation boundary. Historical replay requires the appropriate source/snapshot.
6. Keep the entire annual workspace until the review, execution plan and required records have been safely preserved.

Do not edit generated files under `output/` by hand. The deliberately editable exception is the next-turn input template, `simulation_input_latest.csv` (or your own separate input CSV). `data/lfs/purpose.csv` is the human intent file. `data/lfs/purpose_summaries.csv` and `data/lfs/manifest.json` are written by LFS.

## 1A. LPS — annual source acquisition and factual evidence

For the mutual-fund holdings boundary, use the family's authoritative account statement / CAS evidence.

For the 2027 annual review, the operational source-acquisition step is to obtain the family statement from the current authoritative source (MyCAMS, under the family's present operating procedure) on or around the agreed annual observation date, then preserve the original source unchanged before ingestion.

The source boundary is operational, not architectural: the LPS contract remains source-independent and consumes authoritative evidence rather than a provider-specific domain object.

Policy:

- request the statement comfortably before the earliest family mutual-fund investment;
- include all folios, including zero-balance folios;
- retain the original unmodified source PDFs;
- enter the password interactively and never store it;
- stop and ask the human when parsing produces warnings or ambiguity;
- import the full history at every annual review; and
- review validation before accepting the resulting CURRENT.

The LPS factual collections are family-wide:

```text
data/lps/transactions.csv
data/lps/positions.csv
```

Each record retains investor identity. A Position is identified by `Investor + Folio + ISIN + Slice`. The physical holding is the first three parts. The opening book is `slice-1`.

Run one import per investor from the repository root. The investor name is the filename prefix before `_CAS`, for example `Amma` and `Appanna`. The runner replaces that investor's transactions and reconstructs unit balances. It preserves the exact accepted Slice identities and units of unchanged shared physical holdings. An existing single-Slice holding carries its Purpose to its newly observed units. Full liquidation can zero all Slices without guessing a residual allocation. A new physical holding is observed as unassigned slice-1 until its attribution is accepted. Changed shared holdings (including offsetting transactions with unchanged net units) stop the entire Investor import before either factual file is replaced. Use the evidence-bound human attribution review in section 11D. Previously observed unit-bearing transaction rows must remain present in a full-history CAS, including multiplicity. Corrections/omissions require explicit resolution. It does not fetch NAV or write market value for the imported Investor; run LPS valuation afterward. Do not empty `positions.csv` before import. The password is entered at the prompt and is not stored. `--as-of` rejects later transaction dates; it does not filter the statement. Pricing is the next command.

```bash
python -m lps.cas_import.runner input/<Investor>_CAS_<range>.pdf --investor <Investor> --as-of YYYY-MM-DD
```

The LPS data model has **Transactions and Positions**. Do not introduce a `CurrentState` object or a Portfolio dimension merely to make a view convenient.

## 1B. LPS — valuation semantics

Keep these dates separate:

```text
transaction_through_date
valuation_as_of_date
```

NAV evidence is sparse. Store actual recorded observations only. For a NAV read as of a date, use the latest recorded observation on or before that date.

Do not manufacture holiday/weekend NAVs or interpolate calendar days.

After the statement import, price the family book before LFS:

```bash
python -m lps.runner --as-of YYYY-MM-DD
```

That command asks `lps.nav_engine` to cache mfapi.in history under `data/nav/` for each active holding through the date, asks `lps.valuator` to set market value to units times that NAV, then reconciles `data/lps/transition_manifest.json`. A fund whose newest stored print is already on or after the date is not fetched again. When `data/lps/settlement_mapping.csv` has rows, the reconciler verifies them against actual CAS purchase evidence and an observed redemption before marking the order settled. The steps are in section 11C.

## 1C. Review Fund scope

Review the current formation scope used by LFS. Where the formation-evidence contract is being migrated, the reviewer-selected potential fund universe is the source for additional funds not represented by Positions.

The admission categories are:

- `CURRENT` — already held / currently in family scope;
- `POTENTIAL` — possible new entry.

The 8-year lived-history rule applies to POTENTIAL/new-entry Funds. CURRENT Funds may be younger and remain valid. These categories are admission concepts, not hidden quality rankings or Purpose priorities.

Scheme Name and AMC remain useful factual identity/reference information. Do not add generic Fund attributes such as category or benchmark unless a downstream contract genuinely consumes them.

## 1D. Review Purpose inputs

Review:

```text
data/lfs/purpose.csv
```

The file contains `name,due,desired,monthly_plan`; actual capital is derived from LPS, not a human-editable factual value. Review Purpose identity, target, due date and intended monthly funding. A target or horizon change belongs before LFS formation; do not make it a staging lever.

---

# 2. Run LFS-Main production

Use:

```bash
python -m lfs.runner --as-of YYYY-MM-DD
```

Example:

```bash
python -m lfs.runner --as-of 2026-09-30
```

Optional selected Purposes:

```bash
python -m lfs.runner --as-of YYYY-MM-DD --purposes Retirement Edu_B
```

The LFS-Main analytical chain is:

```text
FUND → TEAM → COMPOSITION → MISSION → FINAL
```

Do not treat TARGET as part of this production run. TARGET is derived after the reviewed Purpose state has passed Purpose Staging and the annual persistence boundary.

A normal annual review does not require deleting `output/`; valid checkpoints are reused automatically.

Do not blindly clear `output/`: it also contains dated Purpose Staging history and human decisions. A normal retry at the same as-of may reuse valid checkpoints. Inspect the failed stage and its logs first; if a clean rebuild is genuinely required, privately archive the existing output and review state before deliberately moving the affected generated evidence aside. Never rerun LFS against changed Purpose inputs in the middle of a staging session and treat the old review as still valid.

---

# 3. MANUAL CHECKPOINT — inspect FINAL

For every Purpose being reviewed, inspect:

```text
output/goals/<Purpose>/final_<Purpose>_summary.csv
```

Confirm:

- the expected file exists;
- production completed successfully;
- a FINAL winner exists; and
- the result is complete and sensible.

If anything is missing or unexpected, stop. Do not edit generated output to make the review continue.

Also inspect `data/lfs/purpose_summaries.csv` for exactly one winner per intended Purpose and a single matching `as_of`. A selected-purpose diagnostic run is not an annual whole-family FINAL sweep. A `singleton_survivor` is a valid selection; absent comparative diagnostics are expected in that case.

The FINAL result is an analytical decision. It is **not** evidence of the family's actual holdings. Once staging begins, keep FINAL frozen. If the source Positions, Purpose targets or FINAL evidence must change, stop and deliberately start a new reviewed session; preserve the old one first.

---

# 4. Purpose Staging

Purpose Staging is the deliberate human reconciliation turn after FINAL. It is a separate stage from LFS-Main production and is not another optimization layer.

Initialize:

```bash
python -m lfs.review_runner init --as-of YYYY-MM-DD
```

Example:

```bash
python -m lfs.review_runner init --as-of 2026-09-30
```

Workspace:

```text
output/purpose_staging/YYYY-MM-DD/
```

Structured state:

```text
purposes_staged.csv
reconciliation_ledger.csv
achievability_latest.csv
staging_state.json
```

The authoritative `data/lfs/purpose.csv` is not changed by INIT. `staging.log` is a forensic log. INIT prepares a whole-family review, next-turn CSV and immutable baseline snapshot. Repeating INIT for the same date is refused to protect the accumulated review. Use `python -m lfs.review_runner review --as-of YYYY-MM-DD` to inspect or recover the completed turn without replaying it.

Purpose Staging does not alter FUND, TEAM, COMPOSITION, MISSION, FINAL, or the selected FINAL Composition.

---

# 5. MANUAL CHECKPOINT — decide the staging turn

The reviewer controls the permitted staging levers:

- `value` — current capital;
- `monthly_plan` — monthly contribution;
- `capital_acquire_pct`; and
- `sip_acquire_pct`.

`desired` and `due` remain fixed context for the staging turn. `analytical_horizon_years` is derived and is not a human Purpose field.

Use the current staging header:

```text
purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct
```

Blank `value` and `monthly_plan` mean unchanged. Blank acquisition percentages mean zero acquisition in this turn. `value` and `monthly_plan` are absolute revised amounts, not signed deltas. Negative numbers and direct increases are rejected; increases are funded by the common pools.

Example:

```text
purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct
Home_Loan,600000,10000,,
Retirement,,,,60
```

Do not create money or SIP by directly increasing `value` or `monthly_plan`. Release from another Purpose first, then acquire from the common pool.

---

# 6. Run a staging turn

```bash
python -m lfs.review_runner turn --as-of YYYY-MM-DD --input path/to/turn.csv
```

The turn:

1. applies the requested staged changes;
2. releases reductions into the capital/SIP pools;
3. applies acquisition percentages to the pool available at the start of the acquisition phase;
4. records the movement in the cumulative ledger;
5. recalculates Achievability; and
6. pauses for review.

Acquisition percentages are not applied sequentially to a shrinking pool. Any unallocated pool remains available for the next turn.

Changing `desired` or the horizon is outside the staging lever set; such a change must be made deliberately in the authoritative Purpose inputs before the relevant analytical review is rerun. It does not create a capital release.

---

# 7. MANUAL CHECKPOINT — inspect every turn

After every turn, the runner prepares a fresh whole-family review, the change since the prior turn, an editable next-turn template, and an immutable snapshot under `simulations/turn_NNN/`. It prints the paths and outstanding pools. If presentation fails after a successful financial turn, use `review` to finish the presentation; do not repeat the financial turn. Existing completed snapshots are never overwritten. Inspect:

```text
output/purpose_staging/YYYY-MM-DD/purpose_review_latest.csv
output/purpose_staging/YYYY-MM-DD/purpose_review_delta_latest.csv
output/purpose_staging/YYYY-MM-DD/simulation_input_latest.csv
output/purpose_staging/YYYY-MM-DD/purposes_staged.csv
output/purpose_staging/YYYY-MM-DD/reconciliation_ledger.csv
output/purpose_staging/YYYY-MM-DD/achievability_latest.csv
output/purpose_staging/YYYY-MM-DD/staging_state.json
```

Check:

- staged Purpose values and dates;
- `pool_capital`;
- `pool_monthly_sip`;
- every release/acquisition in the ledger; and
- Achievability status for finite-target Purposes.

Possible Achievability statuses are:

```text
NOT_APPLICABLE
INSUFFICIENT_EVIDENCE
WITHIN_OBSERVED_TERRAIN
BEYOND_OBSERVED_TERRAIN
```

Repeat as necessary:

```text
review → turn → inspect → review → turn → inspect → …
```

There is no automatic Purpose-priority decision.

## 7A. Additional funding during a review turn

Both common pools accept prospective resources, not factual Positions. The flags specify the **revised total additional amount for this annual review**, not another increment every time. Omit a flag to retain its prior value; both start at zero.

```bash
python -m lfs.review_runner turn --as-of "$AS_OF" \
  --input "output/purpose_staging/$AS_OF/simulation_input_latest.csv" \
  --additional-capital 500000 --additional-monthly-sip 10000
```

This adds ₹5,00,000 of prospective lump-sum money and ₹10,000/month to the pools on the first use. Allocate with the existing percentage columns, in this turn or later. A subsequent capital flag of 600000 adds only ₹1,00,000. Explicit zero revokes the commitment if sufficient resources are available after releases; otherwise reduce allocated Purpose values first. Negative, non-finite and sub-paise amounts are invalid. Both pools reconcile in cents.

Inspect printed commitments, pool balances, ADD_CAPITAL/ADD_SIP or WITHDRAW_CAPITAL/WITHDRAW_SIP ledger rows, and the normal Achievability comparison. Immutable turn snapshots preserve cumulative commitments in the state. The CSV format remains unchanged.

- Staged capital + capital pool = initial displayed capital + additional lump sum.
- Staged monthly SIP + SIP pool = initial monthly SIP + additional monthly SIP.

Commit requires empty pools. Exact TARGET capital equals observed CURRENT plus the additional lump sum with valuation residuals conserved. Monthly funding is saved in purpose.csv. The reviewed-capital publication records the additional amounts and initial monthly budget. No factual Positions or FINAL decisions change. Achievability assumes the proposed lump sum is available at the observation boundary; actual execution timing may differ.

A positive committed lump sum reaches the separate LTS additional-investment plan. The existing capital and new money jointly serve the same reviewed TARGET; actual holdings are retained first. Monthly commitments, including additions, reach the separate monthly SIP plan. Both prospective investment plans follow 50:50 Amma/Appanna funding and Purpose-dedicated folios.

## 7B. Worked review loop, including reversal

Use illustrative Purposes A and B (replace with actual names). Suppose INIT shows A=₹20,00,000 and B=₹10,00,000, with monthly SIP A=₹20,000 and B=₹10,000. The following are three separate inputs, not one combined file.

Turn 1: release ₹5,00,000 and ₹5,000/month from A; assign both to B.

```csv
purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct
A,1500000,15000,,
B,,,100,100
```

Turn 2: release another ₹3,00,000 and ₹2,000/month from A; assign both to B.

```csv
purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct
A,1200000,13000,,
B,,,100,100
```

Turn 3: after inspecting the Achievability changes, decide that Turn 1 was preferable. Release the second transfer from B and assign it back to A.

```csv
purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct
B,1500000,15000,,
A,,,100,100
```

| Completed revision | A capital | B capital | A SIP/month | B SIP/month |
|---|---:|---:|---:|---:|
| INIT | 20,00,000 | 10,00,000 | 20,000 | 10,000 |
| 1 | 15,00,000 | 15,00,000 | 15,000 | 15,000 |
| 2 | 12,00,000 | 18,00,000 | 13,000 | 17,000 |
| 3 | 15,00,000 | 15,00,000 | 15,000 | 15,000 |

After each edit, run `python -m lfs.review_runner turn --as-of "$AS_OF" --input "output/purpose_staging/$AS_OF/simulation_input_latest.csv"`. Inspect the entire family, not just the edited Purposes. The runner updates the template for the next turn and preserves the exact submitted input in the immutable snapshot. An untouched Purpose is still present in the whole-family review.

When pools are partially unallocated, balances carry forward. Acquisition percentages share the pool at the start of that acquisition phase (after releases), rather than being applied to a shrinking balance. If you wish to restore an earlier allocation, read its `simulations/turn_NNN/purposes_staged.csv` and `staging_state.json`, compare with the latest, release excess from current recipients and acquire the required shares of each available pool. Inspect the resulting amounts and correct any residual through another turn. Do not overwrite the working files with the earlier snapshot. There is deliberately no automatic restore-by-turn command: for an annual exercise the human-approved compensating turn is sufficient, preserves the history and avoids additional implementation complexity. Turn 3 above achieves the same financial state as Turn 1, but both Turn 2 and Turn 3 remain in the history.

## 7C. Read the consequences before choosing another turn

Open `purpose_review_latest.csv` to inspect the latest capital, target, monthly funding, frozen selected formation, required annual return and status for each Purpose. Open `purpose_review_delta_latest.csv` to compare the preceding completed turn with the latest. `required_annual_return` is a fraction (0.10 means 10%); `required_return_change_pp` is already in percentage points (0.10 to 0.12 is +2 percentage points). A lower required return generally means lower funding pressure for the same goal; it does not guarantee success. Open-ended goals may have no applicable required return. A status change to beyond observed terrain is information for the reviewer, not an automatic change of FINAL or Purpose priority.

Use the state file to verify both pools and working revision. Empty pools permit commit but do not force it; continue experimenting until satisfied. Each snapshot includes the staged state, cumulative ledger, evidence, state marker and human-facing comparison; turn 0 is a baseline. The runtime snapshots are not automatically part of the annual Git archive. Preserve them privately before deleting output.

## 7D. Stop, resume and recover

At any point before COMMIT, you can stop for the day. Keep the dated workspace and unchanged upstream evidence. To continue, run `python -m lfs.review_runner review --as-of "$AS_OF"`, inspect the latest completed revision, then edit the next-turn template. Never call INIT to resume. If the financial turn succeeded but presentation failed, review regenerates the missing presentation without replaying the financial decision. If a failure occurred during the financial state write itself, inspect state, inputs and ledger against the previous immutable snapshot; automatic recovery of a partial financial write is not guaranteed. Do not run TURN again blindly. A deliberately fresh session for the same date requires preserving the complete old workspace and moving it aside first; do not delete it.

---

# 8. Commit Purpose Staging

Commit only when:

- the reviewer is satisfied;
- `pool_capital = 0`; and
- `pool_monthly_sip = 0`.

Run:

```bash
python -m lfs.review_runner commit --as-of YYYY-MM-DD
```

Before promotion, the authoritative Purpose file is backed up as:

```text
purposes_before_commit.csv
```

The committed intent fields (name, due, desired, monthly_plan) are promoted to `data/lfs/purpose.csv`. The separately persisted `data/lfs/reviewed_capital.json` contains reviewed capital, exact reconciled TARGET amounts, as-of, working revision and source hashes. It survives clearing output and is part of the annual reviewed data. No LPS holdings are changed by this commit. A publication marked PREPARING is incomplete and LTS refuses to consume it. Inspect the backup and working revision; restore the pre-commit intent if needed and deliberately repeat review. Do not bypass the incomplete publication.

A non-zero pool blocks the commit. This prevents an incomplete redistribution from silently becoming authoritative.

---

# 9. MANUAL CHECKPOINT — after Purpose commit

Confirm:

- staging state is `COMMITTED`;
- `data/lfs/purpose.csv` contains the intended state; and
- `data/lfs/reviewed_capital.json` is COMMITTED and has the matching as-of and working revision; and
- `purposes_before_commit.csv` exists in the staging workspace.

---

# 10. Persist the annual Historical Snapshot

The annual snapshot is a **human-controlled Git persistence boundary**. It is not an automatic snapshot engine and not a transaction ledger.

Review intended changes:

```bash
git status --short
git diff
```

Commit only intended annual-review state. Do not blindly use `git add .` when unrelated working-tree changes exist.

Typical deliberate persistence:

```bash
git add data/
git status --short
git commit -m "Archive Lakshya annual review YYYY-MM-DD"
git status --short
```

Do not archive generated runtime material such as:

- `data/cache/`;
- `output/fingerprints/composition/`;
- `staging.log`;
- runtime contents under `output/`.

The durable annual state is reviewed authoritative input plus structured review evidence under `data/`. The full per-turn snapshots currently remain under ignored `output/`; copy the dated staging directory to private annual archival storage, with the date and code revision, if you want the complete human decision trail next year. Do not commit raw personal statements or automatically add the whole workspace.

---

# 11. CURRENT → TARGET

For new reviews, LTS requires a valid committed reviewed-capital publication. A missing or stale publication is an error. For a historical archive predating FUN-001, the explicit command `python -m lts.runner --as-of YYYY-MM-DD --legacy-current-capital` permits replay using unchanged factual CURRENT capital only when the publication is absent. Never use this flag to bypass a new review; a stale or incomplete publication is rejected even with the flag.

**Stop the annual-review workflow here before beginning transition analysis.** The CURRENT → TARGET stage is deliberately separate from LFS-Main and Purpose Staging.

The authoritative annual sequence is:

```text
FINAL
  ↓
Purpose Staging
  ↓
Historical Snapshot
  ↓
CURRENT
  ↓
TARGET
```

The three states must remain distinct:

```text
ANALYTICAL CURRENT
= what the reviewed Lakshya architecture says

ECONOMIC CURRENT
= what the family actually owns at the chosen observation date

TARGET
= what the committed Purpose state + selected FINAL decisions imply should be owned
```

LPS supplies Economic CURRENT. LFS supplies the reviewed formation intent used to derive TARGET. LTS analyzes the path between them.

## 11A. Run LTS

LTS has a production command. Run it after LPS and LFS have shared the same as-of. The date is read from `data/lfs/purpose_summaries.csv`.

```bash
python -m lts.runner --as-of YYYY-MM-DD
```

It writes:

```text
data/lts/materialized_transition_slices.csv
data/lts/cascade_review.csv
data/lts/execution_playbook.csv
data/lts/tax_preflight_report.txt
data/lts/manifest.json
data/lps/transition_manifest.json
```

The plan uses market values already stored on `data/lps/positions.csv`; confirm the book was valued on the same annual boundary as FINAL. If the observation dates or source evidence differ, stop and repair the upstream state and review before generating a new plan. Do not reprice after a reviewed commit and then silently reuse a stale decision. Do not rerun LTS over an outstanding manifest without deliberate review.

The artifacts are a human review plan. They do not place transactions. Check that the materialized slices conserve units for each physical holding and total value across the family, that retained holdings do not change physical identity, that no locked portion is proposed for redemption, and that the playbook and transition manifest agree. Inspect any tax preflight report and its limitations. Review pending orders before approving a new plan. Do not assume the proposed target units of a different fund are established facts.

Source evidence still limits what LTS may conclude. Inspect what the statement genuinely provides for:

- holding/scheme identity;
- units;
- current value;
- observation date;
- account/folio representation;
- acquisition or transaction information;
- cost information and its granularity;
- source-authoritative versus presentation fields; and
- facts the source does not provide.

Do not infer actual holdings from:

```text
funds_in_scope.csv
FINAL summaries
Purpose data
```

Do not manufacture cost basis, acquisition dates, tax lots, exit costs, account semantics, or transaction constraints.

## 11A.1 Additional lump-sum investment instructions

When the committed additional capital is positive, LTS also writes `data/lts/additional_investment_plan.csv`. No additional runner is needed. Inspect this alongside the existing slice matrix and redemption playbook. The cascade first places retained and locked real holdings against the expanded TARGET. Remaining formation gaps are funded by redemption proceeds and prospective new money, proportionally to the remaining gap values before rounding. New money is split 50:50 between Amma and Appanna, with at most a one-paisa difference if the committed total cannot be divided equally. The plan chooses a Purpose-dedicated folio only if its planned attribution remains dedicated; otherwise it uses the existing NEW_FOLIO placeholder convention. Columns include Investor, Folio, ISIN, Slice, Purpose, exact planning value, paise investment amount and rounding delta. Zero-paise rows are not orders. Minimum purchase amounts and actual execution-time costs/NAV are not inferred.

Check that the existing slices conserve actual observed units and wealth; additional investment amounts sum to the declared new lump sum; combined exact planning values meet the reviewed Purpose budgets (subject to the existing cascade adjustments); and the new money is split equally within paise precision. The review CSV reflects combined funding before execution rounding. The manifest separately states CURRENT value, extra capital and TARGET total. A zero commitment has no additional plan artifact. No actual future units are asserted. The separate plan is not an LPS redemption order and must not be entered in the existing redemption settlement map. Keep it for subsequent actual-purchase reconciliation, which is a later increment. Do not manually manufacture Positions or NEW folios.

## 11A.2 Monthly SIP investment instructions

The same LTS invocation writes `data/lts/monthly_sip_plan.csv` when the committed monthly budget is positive. This is the **complete revised recurring plan**, not merely the additional-monthly-sip delta. For each Purpose, multiply its committed monthly_plan by its frozen FINAL Composition weights; the immediate cascade's retained/locked weight adjustments do not change these recurring weights. A Purpose with zero current or immediate TARGET capital may still have a positive SIP. A blank or zero monthly commitment generates no rows for that Purpose.

The plan allocates each fund amount 50:50 between Amma and Appanna, conserving each Purpose budget and the family total at paise precision. Cumulative rounding assigns indivisible paise deterministically; the two Investor totals differ by at most one paisa. Both prospective plans share the same folio/Slice resolution and reuse an intended destination when both address the same Investor/Purpose/ISIN. A new dedicated folio starts at slice-1. A currently dedicated folio that is projected to become shared is not a recurring-investment destination.

Review the CSV's investor, folio, isin, slice, purpose, pre_rounding_monthly_amount, monthly_sip_amount and rounding_delta. Ignore zero-paise rows as instructions. Compare the sum for each Purpose with its committed monthly_plan and the family total with the reviewed budget. Example: a ₹40,000/month Purpose with X=60%, Y=40% produces ₹12,000/month in X and ₹8,000/month in Y for each Investor. The manifest records the total and line count. A zero family monthly budget removes the plan artifact; legacy CURRENT-only replays do not produce a reviewed SIP plan.

This is a desired recurring investment plan, not a set of registered SIP mandates or a factual Position. Compare against actual existing SIP mandates before establishing, modifying or stopping them; do not blindly create duplicates. The plan is checked against reviewed monthly-installment minimums and increments in the purchase preflight (section 11E); actual execution dates, mandate registration, platform acceptance and other constraints remain human responsibilities. LPS does not consume these amounts as actual units, and they are excluded from the redemption settlement manifest. Preserve the plan for subsequent purchase reconciliation. No new runner or human priority algorithm is introduced.

## 11B. What the LTS run does

```text
data/lps/positions.csv + transactions + NAV
        ↓
Economic CURRENT at the shared as-of
        ↓
data/lfs/purpose_summaries.csv weights × committed reviewed TARGET capital
        ↓
RETAIN / REDEEM / REDEEM_LOCKED / INVEST
        ↓
materialized slices for human review
```

`RETAIN` preserves the physical Investor, Folio and ISIN, even if the proposed Purpose changes. LTS may split one holding into multiple Purpose-bearing Slices without requiring a sale. The proposal is not yet a factual LPS attribution. Locked ELSS and equity STCG lots remain subject to the existing lock rules. Existing chosen holdings are retained under the cascade rules; necessary external redemptions/reinvestments are separate from internal reattribution.

ELSS lock-in is already classified. Acquisition-date tax consequences, STCG/LTCG labels, exit loads, transaction costs, liquidity and SIP/STP/SWP sequencing stay unused until source evidence supports them. Purchase minimums and multiples have a separate dated preflight (section 11E).

LTS must not become a second portfolio optimizer and cannot execute transactions automatically.

## 11B.1 Explicit acceptance of fully retained attribution

After reviewing the complete LTS proposal, before external trades or any further CAS import, copy the manifest SHA-256 printed by LTS. Accept only when satisfied. Use exclusive operator access; do not run other writers in parallel.

```bash
python -m lps.runner --as-of "$AS_OF" --accept-retained <reviewed-manifest-sha256>
```

Replace the placeholder with the exact 64-character digest. This is an alternative mode of the existing LPS runner, **not** a valuation/reconciliation run. It verifies as-of, reviewed source and artifact hashes, transaction-derived physical units, retained physical identities and exact valuation conservation. It does not alter Transactions, pending redemption orders or prospective purchase plans. It promotes only holdings with no positive redemption portion. A holding partly or wholly awaiting redemption remains unchanged and is reported as deferred; resolving mixed residual attribution belongs to subsequent physical settlement work.

The durable private record under `data/lps/attribution_acceptances/<manifest-sha256>/` contains the before/after Position books, manifest, reviewed slices and acceptance receipt. The record is published before atomic Position replacement; repeating the same command can finish an interrupted replacement or return the already accepted receipt while sources remain unchanged. A different current book is rejected. Preserve this history privately; the directory is gitignored. After acceptance the old reviewed-capital source Position hash no longer matches the updated book, so do not rerun LTS using that old committed review. Keep the accepted proposal for execution and future reconciliation.

**Routine observation:** a subsequent full-history CAS now preserves unchanged shared Slices. Back up first and use exclusive operator access. If a shared holding has new unit-bearing transactions, the importer stops before replacing either factual file unless the entire holding is liquidated. Do not flatten or hand-edit Slices to bypass this stop. Two-file crash recovery is not yet guaranteed; after a write interruption compare both ledgers against the backup before retrying.

## 11C. Purpose-dedicated folios and settlement

A reinvestment does not join whatever folio the investor already holds in that fund. `RETAIN` stays on the current physical folio. A new purchase reuses a folio only when that folio is already dedicated to the same investor, purpose, and ISIN. Otherwise the order names a placeholder:

```text
NEW_FOLIO_<INVESTOR>_<PURPOSE>_<ISIN_SUFFIX>
```

`NEW_FOLIO_Amma_Edu_B_O01027` is Amma's Edu_B purchase of the fund whose ISIN ends in `O01027`. Marriage, Retirement, and the other purposes in that same fund get their own placeholders.

Indian mutual-fund redemptions apply FIFO inside one folio of one scheme. Lots in another folio are a separate queue. If Edu_B and Retirement purchases share one folio, a later redemption of either goal consumes the oldest units in that folio, including units bought for the other goal. One folio per purpose keeps each goal's acquisition sequence intact.

The playbook is a review plan. Each row has an `order_id` shared by the transition manifest and the human settlement mapping. The source Investor, ISIN, Folio and total units to redeem are explicit, as are the intended target Investor, ISIN, Folio (or prospective placeholder), Slice and Purpose. Execute outside Lakshya. One order is an economic intention: each leg can contain **zero to many actual Transactions**, over different dates. Purchases may begin after the first redemption, before all planned units have been redeemed. Use actual net proceeds, not a fixed amount based on planning NAV. The human maintains the lineage to the order; no re-entry of the intended Purpose is needed.

Import full-history CAS for the affected Investor(s) using the existing CAS runner, then run:

```bash
python -m lps.runner --as-of YYYY-MM-DD
```

| Status | Meaning |
|---|---|
| PENDING | No verified redemption yet |
| PARTIAL | Some, but not all, planned redemption units observed; purchase tranches may already be linked |
| FULFILLED | All planned redemption units observed; human has not yet closed the order |
| SETTLED | All planned units redeemed, at least one actual purchase verified, and human explicitly confirms completion |

For an unambiguous single open order on a source holding, cumulative observed redemptions within its remaining units are matched automatically. A single redemption that exactly covers all remaining orders on its source holding may also be allocated across them. With multiple open orders and partial redemptions, matching an exact quantity alone does not establish lineage: it may be a tranche of another order. Use explicit REDEEM mapping rows. Duplicate indistinguishable transactions, over-redemption, or uncertain grouped partial allocations need human review.

Use the existing human-maintained `data/lps/settlement_mapping.csv`. Its new optional `leg` column defaults to PURCHASE for legacy rows/header; repeated order IDs are expected. Enter positive magnitudes for units and amounts, even for a REDEEM row. For a redemption whose recorded amount is absent, leave amount blank. Each REDEEM/PURCHASE row identifies one actual CAS Transaction; CLOSE has only order_id and leg.

```csv
order_id,actual_folio,actual_units,actual_amount,settled_date,leg
ORD-001,F1,40,20000,2026-10-05,REDEEM
ORD-001,F123,90,18000,2026-10-06,PURCHASE
ORD-001,F1,60,30100,2026-10-09,REDEEM
ORD-001,F123,159,31800,2026-10-10,PURCHASE
ORD-001,,,,,CLOSE
```

Illustrative, not family data. REDEEM rows are optional when auto-matching is unambiguous. Add purchase rows as tranches occur, using the actual folio, units, CAS recorded amount and date. Purchases for one order use the same actual target folio. Investor, ISIN, Slice and Purpose come from the order; actual evidence must match. SIP/switch/dividend events are not assumed to fund the order. Add CLOSE only when the human has completed and reviewed both legs, including any monetary difference. A missing CAS row defers closure. A new purchase cannot be appended to a closed order. A repeated order ID is fine; consuming the same Transaction twice is not. The original order target remains unchanged. Verified purchase linkage confirms the intended Purpose; the subsequent LPS attribution step promotes an entirely explained new holding without repeating the Purpose. The physical settlement reconciler itself never mutates units.

The manifest's execution_progress and the LPS runner show planned, redeemed and remaining source units, cumulative purchased units, recorded redemption and purchase amounts and their difference. If a single redemption covers multiple orders, recorded amount is allocated by unit proportions, not independently observed cash per order. A missing amount remains unavailable, not zero. Alert nonzero differences (including pending reinvestment, deductions or extra cash); do not guess a cause or automatically change a funding amount. CAS recorded amounts do not necessarily equal net bank proceeds. A human CLOSE may accept a genuine difference; no arbitrary tolerance or tax inference.

CAS establishes all physical movements. Reconciliation never debits or credits Positions or creates placeholders. Changed shared holdings and residual attribution use section 11D. Allocation of a partial aggregate Transaction across different orders and purchases combined across orders remain unresolved execution exceptions. Dedicated existing folios keep their prior attribution; fully explained new folios are promoted using verified order linkage. Additional lump-sum and SIP plans are not redemption orders.

**Manifest safety:** before another annual plan, resolve or explicitly retire outstanding orders and privately archive the old manifest, mapping, reviewed artifacts and evidence. Move the old manifest and clear the old mapping only after deliberate review; never reset statuses or carry old order IDs into a new plan. The exporter refuses differing nonempty manifests; exact same proposal is a no-op. The current CLI checks this guard before overwriting reviewed LTS artifacts; review and archive prior orders before planning. Legacy fulfilled/settled orders without verifiable evidence require review.

---

# 12. Errors and recovery

If a command fails:

1. stop;
2. read the error carefully;
3. do not edit generated files to work around it;
4. do not continue to the next checkpoint;
5. repair the input/checkpoint problem or ask for help.

Do not casually delete or overwrite the durable review files:

```text
data/lfs/purpose_summaries.csv
data/lfs/purpose.csv
data/lps/positions.csv
data/lps/transactions.csv
data/lps/settlement_mapping.csv
```

Common issues:

### `Purpose source is missing required intent columns`

Check:

```text
data/lfs/purpose.csv
```

Required columns:

```text
name,due,desired,monthly_plan
```

Capital comes from LPS positions. Horizon is derived from `due`.

### `Unknown Purpose(s)`

Check the spelling against `data/lfs/purpose.csv`.

### `Staging state missing; initialize first`

Run:

```bash
python -m lfs.review_runner init --as-of YYYY-MM-DD
```

### `Acquisition percentages cannot exceed 100%`

Correct the turn CSV so total capital and SIP acquisition percentages are each within 100%.

### `Required MISSION checkpoint is missing`

Stop and repair/rerun the relevant production checkpoint before attempting FINAL.

### `MISSION checkpoint is empty`

Do not manufacture a winner. Inspect and rerun the relevant production stage.

### Commit says the pool is non-zero

Return to staging turns and deliberately reconcile the remaining pool.

### LPS source evidence is ambiguous

Stop. Do not guess. Preserve the original source, inspect the ambiguity, and resolve it with the human before accepting the factual state.

---

# 13. One-page annual checklist

```text
LPS — FACTUAL OBSERVATION
[ ] Obtain authoritative full-history account statement / CAS / source evidence
[ ] For the 2027 review, acquire it from the current authoritative source on/around the agreed annual observation date
[ ] Preserve original evidence; enter password interactively
[ ] Validate source import; stop on ambiguity
[ ] Reconcile family-wide data/lps/transactions.csv
[ ] Reconstruct / validate data/lps/positions.csv
[ ] Price the book at valuation_as_of_date
    python -m lps.runner --as-of YYYY-MM-DD
[ ] Confirm transaction_through_date and valuation_as_of_date separately
[ ] Review Purpose mapping; one Position → one Purpose
[ ] Accept Economic CURRENT only after human review

LFS-MAIN — FORMATION
[ ] Review formation scope and Purpose inputs
[ ] Run production
    python -m lfs.runner --as-of YYYY-MM-DD
[ ] CHECKPOINT: inspect output/goals/<Purpose>/final_<Purpose>_summary.csv
[ ] Confirm FINAL results

PURPOSE STAGING
[ ] Initialize Purpose Staging
    python -m lfs.review_runner init --as-of YYYY-MM-DD
[ ] CHECKPOINT: decide staging turn
[ ] Run staging turn
    python -m lfs.review_runner turn --as-of YYYY-MM-DD --input turn.csv
[ ] CHECKPOINT: inspect staged state, ledger, pools, Achievability
[ ] Repeat turns until satisfied; reverse a decision via a compensating turn if desired
[ ] To resume presentation without a financial turn:
    python -m lfs.review_runner review --as-of YYYY-MM-DD
[ ] CHECKPOINT: capital pool = 0; SIP pool = 0
[ ] Commit Purpose Staging
    python -m lfs.review_runner commit --as-of YYYY-MM-DD
[ ] CHECKPOINT: confirm authoritative Purpose state + backup
[ ] Confirm reviewed_capital.json is COMMITTED with the correct as-of and revision
[ ] Privately preserve dated per-turn review history

HISTORICAL MEMORY
[ ] Review intended annual data/ changes
[ ] Persist annual snapshot
    git status --short
    git add data/
    git status --short
    git commit -m "Archive Lakshya annual review YYYY-MM-DD"
    git status --short

CURRENT → TARGET
[ ] Confirm LPS, LFS, and LTS share one as-of date
[ ] Run LTS
    python -m lts.runner --as-of YYYY-MM-DD
[ ] Review the new manifest without fabricating settlement evidence
[ ] CHECKPOINT: manifest is balanced and availability matches position market value
[ ] Review the execution playbook, materialized slices, cascade review, and tax preflight
[ ] CHECKPOINT: each reinvestment folio is one investor, one purpose, and one ISIN
[ ] Treat the artifacts as a review plan, not an execution instruction
[ ] Place the trades at the AMC
[ ] Record each settlement in data/lps/settlement_mapping.csv
    order_id,actual_folio,actual_units,actual_amount,settled_date,leg
[ ] Import subsequent full-history CAS; verify redemption and purchase evidence, inspect unresolved orders; accept attribution only through the human workflow
    python -m lps.runner --as-of YYYY-MM-DD
[ ] CHECKPOINT: mapped orders are SETTLED and the placeholder folio is the AMC folio
```

---

# 14. Core operating rule

When in doubt:

```text
observe before interpreting
interpret before optimizing
source before schema
human before automation
```

Or, in Lakshya's shorter language:

> **LPS observes. LFS forms. LTS transitions.**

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


## Additional review checklist for the current transition foundation

Before accepting a transition run for human review, verify:

- [ ] lot-level balances are non-negative;
- [ ] available and locked classifications are explicit;
- [ ] Position → Purpose mappings are complete or visibly unresolved;
- [ ] Purpose-level reports reconcile to position market value;
- [ ] every FINAL weight is funded, with RETAIN only for the same Purpose and ISIN;
- [ ] same-day rows are distinguished by running balance before anyone calls them duplicates;
- [ ] availability value matches position market value at the shared as-of;
- [ ] materialized slices trace back to the source Positions;
- [ ] the run is repeatable from a clean `output/` rebuild; and
- [ ] no artifact is presented as an execution instruction.

The existing operating procedure remains in force; this checklist adds transition-specific review gates.

## Purpose lifecycle: introducing a zero-Position Purpose

Declare a new Purpose in the intent file before running LFS; no dummy Position, folio or transaction is needed. A valid Positions file with no active record for that Purpose contributes zero capital. An inactive zero-unit historical record need not have a current NAV. Missing/invalid valuation of an active attributed Position is an error, not zero; an observed allocation to an undeclared Purpose must be resolved before review. The analytical Fund universe must still be available. A dated positive target with neither capital nor future monthly funding has no finite required return; declare funding before formation rather than bypass the scientific gate. A new Purpose with monthly funding can receive a FINAL formation subject to normal qualification; it can receive allocations in staging, or remain at zero immediate TARGET and be funded through the monthly SIP plan. The immediate LTS transition produces no artificial holding for it.

**Closure requirement (not implemented):** When a Purpose is achieved, record actual spending through external evidence, close it through human acceptance and release only the remaining resources to the common pool; redistribute to active Purposes, with Retirement the human's ultimate surplus destination. Preserve historical attribution and actual holdings. Do not merely delete an intent row or clear active Position attribution to simulate closure; the dedicated lifecycle/reconciliation increment must first support that operation.

### LFS capital observation boundary (PR #16 revision)

Run the usual LPS valuation and LFS formation commands at the same current review date. LFS calls the LPS-owned capital projection, which validates current physical units against Transactions and confirms persisted NAV/value against the applicable NAV at T. Stale valuation requires rerunning LPS; later unit-bearing Transactions require a common current review boundary. No historical Position reconstruction or historical Purpose attribution is performed. Inspect `purpose_inputs` in the existing `data/lfs/manifest.json` for exact observed capital and source hashes; do not edit it. Neither intermediate as-of CSV is required. On restart, the capital projection is recomputed in memory. If `--resume-from mission` rejects stale MISSION inputs, use `--resume-from global` to recompute MISSION against valid GLOBAL evidence. Continue to keep generated analytical artifacts under `output/` for local restart; the human-controlled Git persistence boundary remains under `data/`. Latest accepted Slice attribution is used. LTS receives the full book directly from LPS. No new runner or manual copy is required.


## 11D. Observed attribution reconciliation

Use the existing CAS and LPS runners; no separate financial optimizer. The human's verified PURCHASE mapping supplies the order's intended Purpose and Slice. For a new unassigned holding whose complete unit-bearing history consists exactly of linked purchases for one intended Purpose/Slice, the ordinary LPS runner automatically accepts the actual units into that Slice after valuation and settlement verification. This works even before CLOSE if the observed holding is fully explained. Existing dedicated holdings preserve their accepted Purpose. No physical units or Transactions are generated. A mixed/conflicting or unexplained holding needs an explicit human allocation; a residual source holding is deliberately reviewed rather than guessed from a planned residual. Previously accepted exact allocation/evidence is not repeatedly prompted after LPS review. New physical events can require a new review.

### Changed shared holding during CAS import

Run the usual full-history import with the extra option `--review-output output/attribution/Amma_cas_review.csv`. If the imported Investor has a changed shared holding, neither factual file is replaced. The runner prints the required observed unit total for each holding and writes the current Slice rows plus an observation hash. Edit the local review CSV to allocate the observed total exactly among the declared Purposes (delete zero-unit rows, add new canonical `slice-N` rows if needed). Preserve the physical identity and hash for each row. Repeat the same CAS import with `--attribution output/attribution/Amma_cas_review.csv` instead of `--review-output`. The acceptance must cover exactly the ambiguous holdings. If any prior evidence or Slice allocation changed, regenerate the review. Preserve the accepted input and private pre-import backup; two factual file replacements remain individually atomic, not pair-wide crash-safe.

### Post-observation attribution and Purpose closure

Run `python -m lps.runner --as-of YYYY-MM-DD --review-output output/attribution/observed_review.csv` after the normal imports and purchase mapping. Only unresolved observed holdings are written to the review. An explicit `--review-holding 'Amma|F123|ISIN'` selects a holding for deliberate redistribution, including a completed Purpose. Edit the rows to describe the complete accepted unit allocation of each selected holding, not a delta. The schema is `investor,folio,isin,slice,units,purpose,observation_sha256`. Run `python -m lps.runner --as-of YYYY-MM-DD --attribution output/attribution/observed_review.csv` to accept. The command rejects stale evidence, unknown Purposes, duplicate Purpose/Slice or nonconserving allocations. NAV/market value are derived from the common observed NAV. The private acceptance archive stores before/after books and provenance; a generated review is local and never overwritten. Do not edit the authoritative Position CSV directly.

When closing a fulfilled Purpose, first establish actual consumption through source evidence; redistribute any surviving wealth deliberately, without inventing Transactions or discarding units. Use the existing common-pool review for financial decisions when appropriate; actual accepted attribution must reflect observed holdings. Retirement is the human-selected ultimate destination if there is no other need. Release/reallocate the freed SIP commitment explicitly in human intent. Remove the closed Purpose from `data/lfs/purpose.csv` only once no active Position remains attributed to it and its SIP is resolved; old zero-unit history may remain. There is no automatic cash ledger or closure algorithm. A review of a residual source does not assume that its proposed target units survived execution exactly; the human allocates observed units using the accepted proposal as guidance.


## 11E. Scheme purchase minimums and permitted multiples

Maintain `data/lps/purchase_constraints.csv` with reviewed evidence for the precise scheme/plan ISIN and the intended execution channel (record channel and AMC document/platform reference in `source`). Do not infer purchase rules from NAV, asset class, or another plan's ISIN. The repository ships a header-only template, deliberately without invented or assumed values. Populate only needed rules from applicable current source documentation and recheck changes before trading.

```csv
isin,kind,minimum,increment,increment_basis,verified_on,valid_until,source
EXAMPLE,INITIAL,500,100,ZERO,2026-09-01,,Illustrative AMC/channel reference
EXAMPLE,ADDITIONAL,250,100,MINIMUM,2026-09-01,,Illustrative AMC/channel reference
EXAMPLE,MONTHLY_SIP,500,100,ZERO,2026-09-01,,Illustrative AMC/channel reference
```

These values are synthetic, not fund rules. INITIAL is the first purchase in the intended scheme/folio context; ADDITIONAL is a subsequent purchase; MONTHLY_SIP is each monthly installment. ZERO means absolute multiples of increment at or above the minimum; MINIMUM means minimum plus nonnegative integer increments. Both minimum and increment must be positive paise-exact amounts. `verified_on` is the source verification date; optional `valid_until` is inclusive and blank means no known end date, not a guarantee of unchanged terms. One row per ISIN/kind for the selected channel; use `--purchase-constraints PATH` for a separate reviewed rule set. Unknown, future-dated or expired evidence is explicitly not compliant. No universal fallback. This preflight checks only minimum and amount increment, not every AMC restriction (e.g. availability, maximum, investor eligibility, mandate dates or SIP tenure).

Run ordinary LTS as before. The existing LTS manifest contains `purchase_preflight` with check status, dated source, planned amount, nearest permitted amount at/below and at/above, downward residual and upward extra requirement for each relevant line. The rule-file SHA-256 is included in source provenance. No additional generated CSV is needed. The console prints exceptions. For a positive retained destination, lump sums/reinvestment are checked as additional purchases; when a new/empty/fully redeemed destination's sequence is uncertain, both initial and additional possibilities are shown as conditional checks. They are alternative contexts, not duplicate funding. SIP uses monthly installment rules. Zero-paise rows are not purchase instructions. Reinvestment estimates use rounded planned source units times the observed source NAV; they are never certified as actual net proceeds or future purchase amounts.

For an actual tranche, check the intended purchase kind at the execution date (refresh the reviewed source first):

```bash
python -m lts.runner --as-of YYYY-MM-DD --check-investment EXAMPLE INITIAL 700
```

The command reports the amount check and returns nonzero for anything other than COMPLIANT; it never executes an order or writes Positions. Subsequent staggered purchases use ADDITIONAL as applicable. Recheck actual cash available from redemption and the current rule; never treat a planning-date estimate as spendable cash. A successful check is limited to the two recorded constraints, not AMC approval.

The economic plan, FINAL selection, per-Purpose budgets and original 50:50 funding amounts remain unchanged. `REVIEW_REQUIRED` is an alert that the proposals are not ready for execution without resolving the listed issues. LTS still publishes its non-authoritative proposal and order IDs for review; do not execute invalid/unknown lines. A downward alternative leaves uninvested money, an upward alternative requires extra funding. Do not automatically choose either, add their residuals across conditional alternatives, silently transfer resources across Purposes/Investors, or change selected Funds. Human may revisit execution sequencing, reviewed budgets or decide on an explicit residual; a constrained cross-line allocator is deliberately not included. Reconcile actual executed amounts through existing LPS evidence. Before subsequent annual exercise, preserve actual remaining resources and review commitments; do not claim the original proposal is fully executed merely because an alternative was feasible.


## 11F. Correctness consolidation: analytical workspace and review publication

The local `output/.runtime/analytical_inputs.json` binds reusable fingerprints and frontiers to the as-of and the exact normalized NAV histories consumed through that date. Identical inputs support existing restart modes; a changed cutoff, NAV history or admitted fund set requires a fresh analytical workspace. Before starting another annual run, privately archive old analytical output (including the marker, fingerprints, stages, goals and audits), keeping any private staging/review history separately. Do not delete versioned `data/` or fabricate a marker for old fingerprints. An old unbound analytical cache cannot be relabelled; start a full run. FINAL v3 checkpoints require recomputation if older, corrupted, or mismatched in date, horizon, survivor evidence, fingerprint bytes, bootstrap settings or output bytes.

Annual Purpose Staging requires an unmodified whole-family FINAL publication in the existing LFS manifest. A partial `--purposes` run is research only and cannot authorize a family review. Run LPS before LFS and do not change the observed book, Transactions, applicable NAV evidence or Purpose intent between Formation and staging; a changed source requires re-running LFS. Whole-family publication replaces the current summary, removing closed Purpose rows. Keep local Achievability and FINAL completion evidence until review commits. Prior unbound staging sessions must be privately archived and reinitialized against a complete current run. Existing outstanding differing transition orders block CLI export before reviewed LTS artifacts are overwritten; same-proposal replay preserves order lineage. Scheme purchase rules remain a human-maintained input, not an automated discovery task.

## 11G. System acceptance and operational readiness

See [annual operational runbook](Lakshya_Annual_Runbook.md) and [system acceptance](architecture/system_acceptance.md). LTS now rejects inconsistent physical Position/Transaction totals and unit-bearing events beyond T before lot calculation. Interrupted CAS pair publication requires recovery of both files from a coherent private backup, then replay. Do not bypass these checks. Measure the actual private annual workload before undertaking further performance optimizations.

## 11H. Fresh-sequence cleanup boundary

The normal operating convention is to clean the completed `output/` tree, including hidden runtime files, **once before the first LPS CAS import of a fresh annual sequence**. Keep the workspace throughout the sequence and through same-input retries or an unfinished review. Preserve durable `data/` and private acceptance evidence, including the previous tax preflight estimate for planning. A private copy of completed transient output is optional, not an input to the next annual exercise. The clean-start variant of the two-year system acceptance test exercises this boundary explicitly (SYS-24). Earlier advice to archive output applies when you want to preserve optional review history or unfinished working material; it is not a functional prerequisite for a new sequence.
