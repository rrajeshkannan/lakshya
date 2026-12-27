# Lakshya — Annual Runbook

**LPS observes. LFS forms. LTS transitions.**

Use this guide once or twice a year. Run one step at a time, entering commands individually.
Stop if a command fails or a check does not pass.
Lakshya prepares a plan; it does not place trades.
The family approves decisions, and authorized account holders execute them.
At completion, each annual runner answers four questions in Terminal:
**Accomplished** (what completed), **Attention** (what needs review),
**Inspect** (which files to open), and **Next** (what to do next).
A completed operation may still need human action before the next stage.
The same four-section summaries are appended, in chronological order, to
`output/annual_run.log`, including failed commands and every completed review turn.
Reopen this file to recover guidance after closing or clearing Terminal.
It records the runner and local time with its UTC offset; it is not a financial hand-off.
It does not capture verbose computation, raw command arguments or passwords.
An abrupt process or machine termination may prevent a final entry.
If the journal cannot be written, Terminal warns; inspect actual persisted state before retrying.
Expected input and state errors stop the command and save diagnostic details in
`output/.runtime/<runner>_error.log`.
Read the error and follow the recovery guidance before retrying.

CAS means Consolidated Account Statement, NAV means net asset value, and ISIN identifies a fund scheme.

## 1. Prepare

Open Terminal in the Lakshya repository (containing `pyproject.toml`, `data/` and `python/`).
Use Bash or zsh on macOS/Linux. Run Lakshya in only one session.
Resuming an unfinished run? See [Recover from an interruption](#recover-from-an-interruption).

**First-time setup only:** install Python 3.14 or later, then create an environment outside the repository:

```bash
python3.14 -m venv "$HOME/.lakshya-venv"
```

**Every annual run:** use the approved code revision.
Activate the environment, install Lakshya and run the tests. Do not upgrade mid-run.

```bash
source "$HOME/.lakshya-venv/bin/activate"
python --version
python -m pip install -e ".[test]"
git status --short
git log -1 --oneline
python -m pytest -q
```

Stop if tests fail or changes are unexplained.

Choose one observation date for the family's review.
Replace `YYYY-MM-DD` with that date (for example, `2026-12-26`):

```bash
AS_OF=YYYY-MM-DD
```

Keep this date through Steps 2–6.
If you reopen Terminal, reactivate the environment and set the date again.

Before starting:

- Back up all of `data/` privately, including Git-ignored `data/lps/attribution_acceptances/`. Preserve previous plans, tax estimates, order records and original CAS PDFs. Record the code revision and review date.
- Check `data/lps/transition_manifest.json` and `data/lps/settlement_mapping.csv`, if present. Reconcile previous orders with new CAS evidence in Step 2. Leave both files intact until reconciliation is complete. Never mark an order complete just to allow a new plan.
- Obtain full-history CAS PDFs for both investors from the authoritative provider (currently MyCAMS). Cover the earliest investment through the observation date; include zero-balance folios. Keep originals privately. Save unchanged copies as `input/Amma_CAS.pdf` and `input/Appanna_CAS.pdf`.

**Clean `output/` now, once only**, before the first CAS import.
Save unfinished work first; copying completed outputs is optional.
Run `pwd` to confirm you are in the Lakshya repository before cleaning.

```bash
rm -rf output
mkdir -p output
touch output/.gitkeep
```

Never delete `data/`.
Do not clear `output/` between steps, review turns, settlement runs or same-input retries.

## 2. LPS — Establish what we own

Import each investor's CAS. Enter the PDF password when prompted.
Terminal does not display the password as you type it.
Wait for `PASS` before importing the next statement.
PASS confirms factual import, not accepted Purpose attribution or NAV valuation.
Non-zero opening units or a closing balance mismatch block import before factual replacement.
Check the source statement and obtain a corrected full-history CAS if necessary.
Resolve the discrepancy before retrying; never invent missing Transactions.

```bash
python -m lps.cas_import.runner input/Amma_CAS.pdf --investor Amma --as-of "$AS_OF"
python -m lps.cas_import.runner input/Appanna_CAS.pdf --investor Appanna --as-of "$AS_OF"
```

Then value the holdings at the observation date and reconcile previous execution evidence:

```bash
python -m lps.runner --as-of "$AS_OF"
```

Check `data/lps/transactions.csv` and `data/lps/positions.csv`:

- Both statements passed validation; units and folios agree with the statements.
- The printed valuation date matches `AS_OF`. Active and historical zero-unit holdings are counted separately. Market value is units × the last observed NAV on or before that date.
- Every active holding has an accepted Purpose allocation. Resolve `Attribution review` and evidence-linkage issues.
- If a prior transition exists, its plan date and the current reconciliation observation date are reported separately. Review `Unresolved` messages. Recorded amount differences or unavailable redemption amounts can remain visible after order closure. Preserve the family's review of these discrepancies instead of changing the evidence.

If a shared holding changed or an allocation is missing, use [Resolve attribution](#resolve-attribution).
Never edit Transactions or Positions directly.
A CAS ending after the observation date is not suitable for historical replay.
The date option does not truncate the statement.

If earlier orders remain open, pause here and [reconcile actuals](#reconcile-actuals).
Resume Step 3 only after resolving or explicitly retiring prior orders.
If reconciliation uses a new date, complete Step 2 at that date for both investors.

## 3. LFS — Form the investment plan

Check these two human inputs before running Formation:

| File | What to check |
|---|---|
| `data/lps/funds_in_scope.csv` | Include every active held fund and any additional family-approved candidate. Columns: `isin,asset_class,is_elss,formation_eligible`. Asset class is `equity` or `debt`; both flags are `yes` or `no`. The family's new-entry history policy (8 years) is a human admission decision, not an automatic filter. |
| `data/lfs/purpose.csv` | Columns: `name,due,desired,monthly_plan`. Use ISO dates (YYYY-MM-DD), target amount and monthly amount in rupees. Use `0` for no monthly funding in a finite-target Purpose (do not leave the monthly field blank). Open-ended Purposes may leave due/desired blank. A new Purpose may have no holdings; a positive dated target needs capital or planned monthly funding. Formation supports analytical horizons of at least 3 years. |

Mark a fund `formation_eligible=no` to omit it from Formation calculations.
Keep its row while any investor holds active units, including restricted lots.
For an existing three-column file, add the new column and decide `yes` or `no` for every row.
There is no implicit eligibility default.

```csv
isin,asset_class,is_elss,formation_eligible
EXAMPLE_EQUITY,equity,no,yes
EXAMPLE_DEBT,debt,no,no
```

LFS checks complete active-holding coverage before loading analytical histories.
Resolve reported missing ISINs before retrying; do not delete factual holdings.
LPS still values excluded holdings and includes their capital in Purpose balances.
LTS rechecks completeness and uses all classifications, not the eligibility flag.
Existing excluded funds cannot appear in FINAL; LTS plans redemption of unlocked units under its usual rules.
Restricted units stay retained. An eligibility change is not an execution instruction.

If a finite Purpose is fulfilled but still has capital or monthly SIP, keep it declared.
Set `desired` to `0` before Formation once the family confirms no remaining target.
Use `NA` for `due` if its deadline no longer applies; preserve its previous intent privately.
Either revise its monthly commitment before Formation or release it through the SIP pool in Step 4.
Address residual capital through Purpose Staging.
Remove the Purpose only after the closure checks in Step 8.

If the scope includes unheld Formation-eligible funds, ensure their NAV histories are available and current using [NAV coverage for additional funds](#nav-coverage-for-additional-funds). LPS valuation fetches NAV history for active holdings only.

Run the complete family Formation (the expensive step):

```bash
python -m lfs.runner --as-of "$AS_OF" --workers 2
```

Two workers is a starting point. Wait for successful completion.
For stage progress, see `output/.runtime/formation_run.json`.
For detailed troubleshooting, see `output/.runtime/formation_pipeline.log`.
Check `data/lfs/purpose_summaries.csv` for one FINAL Composition per active Purpose, all at `AS_OF`.
A Composition lists funds and weights; a sole survivor is valid.
Check that `data/lfs/manifest.json` includes `final_publication` for the chosen date.
This durable file binds input and FINAL evidence; runtime progress is kept separately.
Partial Purpose analysis is not a whole-family publication; complete Formation before staging.
For detail, see `output/goals/<Purpose>/final_<Purpose>_summary.csv`.

**Stop if any Purpose has no valid FINAL.** Do not edit the summary or change the selection.
Until LTS completes, keep the book, NAV evidence, Fund scope and Purpose targets unchanged.
Formation binds the complete normalized scope, including eligibility decisions.
Only eligible funds contribute analytical NAV histories through the observation date.
Review and LTS reject changes to this evidence; archive old analytical output and rerun Formation after a scope change.
Change funding only through the review in Step 4.

## 4. Review the allocation with the family (Purpose Staging)

Initialize once:

```bash
python -m lfs.review_runner init --as-of "$AS_OF"
```

Open `output/purpose_staging/<AS_OF>/` (replace the date in the path). Focus on:

| File | Read or edit? |
|---|---|
| `purpose_review_latest.csv` | Read staged capital, desired future amount, monthly contribution, selected Formation, required and observed upper annual return, comparison horizon and Achievability. |
| `purpose_review_delta_latest.csv` | Read what changed since the previous turn. |
| `simulation_input_latest.csv` | **Edit this file** to propose the next turn. Keep the header. |
| `simulations/turn_000.json`, `turn_001.json`, … | Read-only history of the baseline and each completed turn. |

Each JSON snapshot contains the submitted input, staged allocations and pool balances.
It also contains Achievability, reconciliation and the review comparison.
The latest review and input CSVs remain convenient for Excel.
Never edit the JSON snapshots or other generated working files.

Achievability compares required return with observed historical evidence.
It does not promise that the goal will be achieved.
In the staging CSV, a rate of `0.10` means 10%.
In the delta CSV, a rise of `2` percentage points means 10% to 12%.
Staged capital is the working allocation today; desired amount is the future financial target.

| Achievability status | Meaning |
|---|---|
| `within_observed_terrain` | Within observed evidence. |
| `beyond_observed_terrain` | Needs attention. |
| `insufficient_evidence` | Unknown; not enough evidence. |
| `not_applicable` | No finite goal comparison. |
| `unfunded` | Positive finite goal with no capital or monthly funding; cannot commit. |

If the family wants to change funding, edit the next-turn CSV.
Two separate common pools hold released capital and monthly SIP (systematic investment plan) commitments.

| Column | Enter |
|---|---|
| `purpose` | Existing Purpose name. |
| `value` | Revised **lower or unchanged** capital in rupees; blank means unchanged. |
| `monthly_plan` | Revised **lower or unchanged** monthly amount; blank means unchanged. |
| `capital_acquire_pct` | Percentage of available capital pool to acquire (0–100). Blank means zero. |
| `sip_acquire_pct` | Percentage of available monthly SIP pool to acquire (0–100). Blank means zero. |

For each pool, acquisition percentages must add up to at most 100.
Each percentage applies to the pool after this turn's releases and new contributions.
Any remainder carries to the next turn.
Never increase capital directly or edit other generated files.

Example only: Purpose A starts with ₹100,000 and ₹5,000/month.
Reduce it to ₹80,000 and ₹4,000/month.
Assign 100% of both available pools to Purpose B:

```csv
purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct
A,80000,4000,,
B,,,100,100
```

Run the turn:

```bash
python -m lfs.review_runner turn --as-of "$AS_OF" --input "output/purpose_staging/$AS_OF/simulation_input_latest.csv"
```

To introduce additional new money, add the optional flags when running a turn (illustrative numbers only):

```bash
python -m lfs.review_runner turn --as-of "$AS_OF" --input "output/purpose_staging/$AS_OF/simulation_input_latest.csv" --additional-capital 100000 --additional-monthly-sip 5000
```

Those flags set **total extra commitments for this annual review**, not incremental amounts.
Omit a flag to keep its previous total.
Use zero to revoke it only if the corresponding released pool covers the reduction.
Allocate new resources through the same percentage columns.

Inspect the updated review, its changes and both pool balances printed in Terminal.
Discuss the results with the family.
For another turn, edit the newly generated template and run the command again.
To undo a decision, make a compensating turn; do not restore an old snapshot.

When taking a break during staging, keep the workspace.
Use `review` to inspect the last completed turn before changing anything:

```bash
python -m lfs.review_runner review --as-of "$AS_OF"
```

If publication was interrupted, `review` completes the snapshot without replaying the turn.
It can recreate missing review CSVs, but never restores financial working state.
An internal pending input file is retained until its JSON snapshot is published.

The previous release kept snapshots in individual turn directories.
To continue such a workspace, use the previous release until its review completes.
Alternatively, archive the old workspace and initialize a fresh review.
Do not mix formats or delete an unfinished review.

## 5. Commit the family's approved funding

If no funding changes are needed, you can commit directly after initialization.
An intermediate turn can show `unfunded` for a positive dated target with no resources.
Give it capital, monthly funding or both before committing.
In every case, commit only after family approval **and when both pools are zero**:

```bash
python -m lfs.review_runner commit --as-of "$AS_OF"
```

Check these things before proceeding:

- `data/lfs/reviewed_capital.json` is marked `COMMITTED` for the correct date.
- `data/lfs/purpose.csv` contains the approved monthly commitments.
- The selected FINAL remains unchanged.
- `data/lfs/approved_purpose_review.csv` shows the approved review at `AS_OF`.
  Read this file for the observed versus approved capital and monthly SIP,
  desired target, due date, selected Formation and before/after Achievability.

The approved review is a single durable, human-readable snapshot, published only on commit.
It replaces the previous approved review; retain older versions with the private annual archive.
Amounts are displayed to paise and columns ending in `_pct` are percentages (10 means 10%).
The historical upper return is evidence, not a forecast or guarantee.
Blank comparison fields mean no applicable return or evidence.
The committed marker records the report hash; a missing or PREPARING marker
or mismatched date means the displayed report is not a completed approval.
The report is not an LTS input. Exact TARGET amounts remain in `reviewed_capital.json`.
Individual turns remain only in `output/`.

This commits funding intent, not actual holdings.
A missing or `PREPARING` publication is not valid.
After a successful commit, proceed to Step 6; do not initialize or commit again.

## 6. LTS — Prepare the transition

**Before replacing a previous plan:** resolve or explicitly retire its orders.
Record the reason and any remaining action for retired orders; retirement is not settlement.
Privately archive the old plan, manifest and mapping.
Move `data/lps/transition_manifest.json` out of the active folder.
Reset `data/lps/settlement_mapping.csv` to its header only:

```csv
order_id,actual_folio,actual_units,actual_amount,settled_date,leg
```

Never reset either file during reconciliation or same-plan retries.
Update verified scheme rules; see [Purchase rules](#purchase-rules).

```bash
python -m lts.runner --as-of "$AS_OF"
```

Terminal summarizes current portfolio value, retained and gross redemption value,
approved target capital, additional lump sum and total monthly SIP.
These are plan-date amounts, not guaranteed execution proceeds.
A completed LTS proposal is not execution approval.

Review these files before approving the proposal:

| File in `data/lts/` | What it tells us |
|---|---|
| `materialized_transition_slices.csv` | Which existing units stay, change Purpose, or need redemption; locked units must stay. |
| `cascade_review.csv` | Why immediate allocation differs from nominal FINAL weights. |
| `execution_playbook.csv` | Planned redemption and reinvestment, with an order ID for each line. |
| `additional_investment_plan.csv` (if extra capital) | How to invest new lump-sum money. |
| `monthly_sip_plan.csv` (if monthly budget) | Complete revised monthly SIP plan, not extra SIP alone. Compare with existing mandates. |

The playbook, additional investment plan and monthly SIP plan include an `as_of` column.
This is the plan's observation date, not the actual execution date.
They also show scheme names from local NAV evidence next to their ISINs.
A blank name means the descriptive metadata is unavailable; verify the ISIN before execution.
ISIN remains the authoritative identity. No additional input or network request is required.
| `tax_preflight_report.txt` | Estimated tax impact for planning and reserving funds; not actual tax assessed or paid. |
| `manifest.json` | Totals, source/artifact hashes and purchase-rule checks. |

Before approving, check:

- All current units and value are accounted for. Terminal shows `Lot locks applied: True`; locked units stay retained.
- The playbook agrees with `data/lps/transition_manifest.json`.
- New-money and monthly budgets match commitments. Both split equally between Amma and Appanna, subject to paise rounding.
- Folios are correct. `NEW_FOLIO_...` is only a placeholder.

**REVIEW_REQUIRED or unknown purchase rules are not approval.**
Check actual scheme rules and cash amounts before any external instruction.
The tax report derives the financial year from the observation date.
It separates equity and debt/other proceeds, historical FIFO cost and estimated gains.
The equity-only scenario assumes 12.5% and the full ₹1,25,000 annual allowance per investor.
These reference parameters come from section 198 of the [Income-tax Act, 2025, as amended by Finance Act, 2026](https://www.incometaxindia.gov.in/documents/d/guest/income_tax_act_2025_as_amended_by_fa_act_2026-pdf#page=260).
Debt/other tax requires separate review; the displayed equity subtotal is not total tax.
Check the applicable rules and remaining allowance for the actual sale year.
Verify actual costs, grandfathering, other gains/losses, surcharge and cess independently.
The file remains durable for planning.

Wait for successful LTS completion and copy the printed `LTS review manifest SHA-256`.
After family approval and review of outstanding checks, accept attribution for fully retained holdings before execution or a new CAS:

```bash
python -m lps.runner --as-of "$AS_OF" --accept-retained REVIEWED_MANIFEST_SHA256
```

Replace `REVIEWED_MANIFEST_SHA256` with the printed 64-character hash.
This accepts fully retained slices without sales; holdings awaiting redemption are deferred.
Terminal identifies accepted and deferred holdings and the durable acceptance receipt.
Do not rerun LTS against the old review after acceptance; Positions have changed.

**Before execution, archive the approved plan**, hash and acceptance receipts (see Step 8).

## 7. External execution and reconciliation

### Execute the approved plan

The authorized account holders execute the approved plan outside Lakshya:

- Use the actual units to redeem, actual cash proceeds and permitted amounts. Use the intended dedicated folio per investor, Purpose and fund; record the real folio for a new purchase. Resolve exceptions before executing the affected lines.
- Keep order IDs and actual transaction evidence for both legs. Reinvestment may happen in tranches. Extra lump-sum investments and monthly SIPs are separate from redemption orders; do not add them to the redemption settlement map.
- Compare the revised recurring plan with existing SIP mandates; establish, change or stop them as needed, not duplicate them.
- If the committed monthly budget is zero, `monthly_sip_plan.csv` is absent. Confirm the zero total in the manifest and explicitly resolve all existing SIP mandates.

### Reconcile actuals

Do not repeat completed external orders during reconciliation.
For later observations, obtain updated full-history CAS files for each affected investor.
Set `AS_OF` to the new **observation** date. Repeat Step 2's relevant CAS imports.
Do not clean `output/`.

Before valuation, link actual CAS evidence to original order IDs in `data/lps/settlement_mapping.csv`:

```csv
order_id,actual_folio,actual_units,actual_amount,settled_date,leg
EXAMPLE,FOLIO1,40,20000,2026-10-05,REDEEM
EXAMPLE,FOLIO2,90,19800,2026-10-06,PURCHASE
```

The example is fictitious. Keep the existing header and use actual order IDs.
Enter positive units and amounts, and the dates recorded in the CAS.
Include `REDEEM` rows when automatic linkage is ambiguous.
Leave the redemption amount blank only if it was not recorded.
One order may have several rows per leg.
Do not add the same actual transaction twice. Leave unreviewed orders open.

After saving the mapping, run:

```bash
python -m lps.runner --as-of "$AS_OF"
```

Check the printed progress and order status in `data/lps/transition_manifest.json`:

| Status | Meaning |
|---|---|
| `PENDING` | No planned redemption units observed yet. |
| `PARTIAL` | Some planned redemption units observed. |
| `FULFILLED` | Fully redeemed, awaiting explicit closure. |
| `SETTLED` | Verified purchases and explicit closure. |

Review discrepancies; recorded redemption minus purchase is not automatically tax, charges or cash.
Once all planned redemption units are observed and actual purchases verified, the family reviews differences.
Only then append a closure row for the actual order ID, for example:

```csv
EXAMPLE,,,,,CLOSE
```

Rerun the same LPS observation command. Confirm the order is `SETTLED`.
Keep recorded differences; do not erase or adjust evidence to eliminate a warning.
LPS establishes actual units only from the CAS.
It can accept an unassigned new holding when its entire history matches the reviewed purchase lineage.
Resolve other attribution through [Resolve attribution](#resolve-attribution).
If orders remain open, repeat reconciliation when fresh CAS evidence becomes available.

## 8. Finish and preserve

Privately archive `data/`, including acceptance receipts and settlement evidence. Preserve original CAS PDFs alongside it.
Record the review date and code revision.
Version durable outcomes before execution and after actual reconciliation.

**Only in the family's private Git repository:** check for unrelated staged files, then review changes.

```bash
git status --short
git add data/
git diff --cached --stat
git diff --cached
```

Commit only after confirming the staged contents are correct:

```bash
git commit -m "Archive reviewed Lakshya outcomes"
```
The ignored acceptance receipts belong in the private backup, not the public repository.
Never commit CAS PDFs or passwords. Never push private records to a public repository.

Remove a completed Purpose from `purpose.csv` only after observing actual consumption.
Accept redistribution of remaining units and explicitly release or reallocate its monthly SIP first.
Choose either funding approach before starting the annual sequence:

- Before Formation, edit `monthly_plan` directly in `purpose.csv` to reflect decided commitments.
  Set the fulfilled Purpose's commitment to zero and transfer it explicitly to other Purposes.
  Formation then uses the revised funding baseline and may select different Compositions.
- During Purpose Staging, release the old commitment into the SIP common pool.
  Allocate it through staging turns; the selected FINAL Compositions stay frozen.

Neither approach changes the actual SIP mandates or attributed units.
Use ordinary review and attribution; Retirement can receive surplus if the family chooses.
Never delete a goal just to erase its holdings.

Keep `output/` until the next annual sequence. Discard it then, after preserving required evidence.

---

## When something needs attention

### Resolve attribution

Use these commands for ambiguous attribution or deliberate redistribution.
The review CSV describes all observed units of each affected holding, not just changes.
Keep investor, folio, ISIN and observation hash unchanged.
Assign positive units to unique canonical `slice-N` rows and declared Purposes.
Match the printed observed unit total. Never hand-edit Positions.

**Changed shared holding blocks a CAS import:** for the affected investor, request a review CSV, edit it and retry the same CAS import with the reviewed file. Example for Amma:

```bash
python -m lps.cas_import.runner input/Amma_CAS.pdf --investor Amma --as-of "$AS_OF" --review-output output/amma_cas_review.csv
```

Edit the generated CSV, then retry with:

```bash
python -m lps.cas_import.runner input/Amma_CAS.pdf --investor Amma --as-of "$AS_OF" --attribution output/amma_cas_review.csv
```

Use the other investor's filename and label if needed.
Both factual files remain unchanged when ambiguous allocation blocks import.

**Unassigned or residual holdings after observation:** generate a review, edit it, then accept:

```bash
python -m lps.runner --as-of "$AS_OF" --review-output output/observed_review.csv
```

Edit the generated CSV, then accept with:

```bash
python -m lps.runner --as-of "$AS_OF" --attribution output/observed_review.csv
```
For deliberate redistribution, add `--review-holding 'INVESTOR|FOLIO|ISIN'` to the review-generation command.
Replace the three identifiers; repeat the option to select multiple holdings.
Review files are not overwritten; use a fresh filename if evidence changed.
Accepted allocations have durable private receipts.

### NAV coverage for additional funds

If any Formation-eligible fund is not currently held, refresh NAV coverage before Formation.
Run the existing LPS helper from the repository root with the same date:

```bash
python - "$AS_OF" <<'PY'
import sys
from datetime import date
from pathlib import Path
from lps.funds_in_scope import load_funds_in_scope
from lps.nav_engine import ensure_nav_coverage

ensure_nav_coverage(
    as_of=date.fromisoformat(sys.argv[1]),
    isins=[fund.isin for fund in load_funds_in_scope()],
    data_root=Path("data"),
)
PY
```

This fetches missing NAV coverage from mfapi.in. Do not invent missing history or rebase NAV.

### Purchase rules

Edit `data/lps/purchase_constraints.csv` manually.
Use the scheme/plan ISIN and actual channel's documented rules for each intended purchase.

```csv
isin,kind,minimum,increment,increment_basis,verified_on,valid_until,source
EXAMPLE,INITIAL,500,100,ZERO,2026-10-01,,Illustrative source only
```

Kinds: `INITIAL` (first purchase), `ADDITIONAL` (later purchase), `MONTHLY_SIP` (each installment).
`ZERO` means a multiple of increment at or above minimum.
`MINIMUM` means minimum plus multiples of increment.
Record the real verification date, optional expiry and source/channel.
The example is not a scheme rule.

Check an actual amount at its planned execution date, replacing the example values:

```bash
python -m lts.runner --as-of YYYY-MM-DD --check-investment ISIN INITIAL 700
```

Only `COMPLIANT` passes the recorded amount checks.
It does not confirm AMC eligibility or execution approval.
Unknown or expired rules, infeasible amounts and displayed rounding residuals need an explicit decision.
Do not silently round up/down or reallocate money.

### Recover from an interruption

| Problem | What to do |
|---|---|
| CAS or ledger problem | Stop all runners. If the paired Transactions/Positions write was interrupted, restore **both** files from the same coherent private pre-import backup, then replay the full CAS and reprice. |
| LFS interrupted with unchanged inputs | Rerun the same LFS command; valid work is reused. If MISSION is complete and FINAL is missing, add `--resume-from mission`. If MISSION needs recomputation and GLOBAL is valid, use `--resume-from global`. |
| Changed as-of, NAV or Fund scope | Start a deliberately fresh analytical workspace after preserving unfinished material; rerun the complete Formation using validated inputs. Do not reuse old results. |
| Missing complete Formation provenance (including older publications) | Preserve prior evidence privately. Start a fresh Formation and review; do not retrofit old hashes. |
| Changed book/intent during review | Stop. Revalidate LPS and regenerate whole-family FINAL; preserve/move the stale review workspace aside before reinitializing. |
| Review interrupted | Use `review` to inspect/resume the last completed staging turn. Never replay a turn blindly. A partially written commit needs manual recovery from the backup and prior snapshot; ask for help. |
| Review already committed | Check Step 5's committed publication. Resume at Step 6, or Step 7 after retained attribution was accepted. Reconcile only for orders already executed. Do not repeat `init`, `turn` or `commit`. |
| Commit refuses non-zero pool | Allocate the remaining capital and/or SIP with another reviewed turn. |
| LTS refuses old orders | Resolve or explicitly retire and privately archive old manifest and mapping before replacement. Never bypass the guard or attach new execution evidence to an old order. |

**If unsure, stop and ask.** Keep the error, inputs and workspace.
Never alter generated hashes, invent missing evidence or bypass a consistency check.

For design decisions and verification, see [Architecture](Lakshya_Architecture.md).
