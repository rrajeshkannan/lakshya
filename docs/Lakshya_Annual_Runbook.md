# Lakshya — Annual Runbook

**LPS observes. LFS forms. LTS transitions.**

Use this guide once or twice a year. Run one step at a time and check its result before moving on. Lakshya prepares a plan; it does not place trades. The family approves the decisions; authorized account holders execute them. CAS, NAV and ISIN mean account statement, net asset value and fund-scheme identifier, respectively.

## 1. Prepare

Open Terminal in the Lakshya repository (the folder containing `pyproject.toml`, `data/` and `python/`). These commands use Bash or zsh on macOS/Linux.

**First-time setup only:** install Python 3.14 or later, then create an environment outside the repository:

```bash
python3.14 -m venv "$HOME/.lakshya-venv"
```

**Every annual run:** activate it, install the reviewed version and check the software.

```bash
source "$HOME/.lakshya-venv/bin/activate"
python --version
python -m pip install -e ".[test]"
git status --short
git log -1 --oneline
python -m pytest -q
```

Stop if the tests fail or there are unexplained changes.

Choose one observation date (the date of the family's review). Replace `YYYY-MM-DD` with that date:

```bash
AS_OF=YYYY-MM-DD
```

Keep this same date through Steps 2–6. If you reopen Terminal, reactivate the environment and set the same date again.

Before starting:

- Back up the entire `data/` folder privately, including the ignored `data/lps/attribution_acceptances/` directory. Keep the previous tax estimate, plans and order records. Keep the original CAS PDFs and record the code revision and review date.
- Check `data/lps/transition_manifest.json` and `data/lps/settlement_mapping.csv`. If previous orders need new CAS evidence, reconcile them in Step 2 before proceeding. Never erase evidence or mark an order complete just to allow a new plan.
- Obtain full-history Consolidated Account Statements (CAS) from the authoritative provider (currently MyCAMS), for both investors, through the chosen observation date. Include zero-balance folios and start before the earliest investment. Save the unchanged PDFs locally as `input/Amma_CAS.pdf` and `input/Appanna_CAS.pdf`. Preserve the originals separately. Never publish PDFs, passwords or family records.
- Review the old annual plan before replacing it. After previous orders are resolved or explicitly retired, preserve the manifest and mapping in the private archive. Move the old transition manifest out of the active data folder and reset the mapping to its header only before generating a different LTS plan (Step 6). Keep `order_id,actual_folio,actual_units,actual_amount,settled_date,leg` as the mapping header. Do not reset them while reconciling existing orders.

**Clean the completed transient workspace now, once only**, immediately before the first CAS import of this new sequence. Save any unfinished work first. A copy of completed `output/` is optional.

```bash
rm -rf output
mkdir -p output
touch output/.gitkeep
```

Never delete `data/`. Do not clear `output/` between steps, review turns, settlement runs or same-input retries.

## 2. LPS — Establish what we own

Import each investor's CAS. Enter the PDF password when prompted.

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
- The printed valuation date matches `AS_OF`. Market value is units × the last observed NAV on or before that date.
- Every active holding has an accepted Purpose allocation. No unexplained order or attribution remains.

If a shared holding changed or an allocation is missing, use [Resolve attribution](#resolve-attribution). Never edit Transactions or Positions directly. A CAS ending after the observation date is not an acceptable historical replay; the date option does not truncate it.

## 3. LFS — Form the investment plan

Check these two human inputs before running Formation:

| File | What to check |
|---|---|
| `data/lps/funds_in_scope.csv` | Include every held fund and any additional family-approved fund. Columns: `isin,asset_class,is_elss`. Asset class is `equity` or `debt`; ELSS is `yes` or `no`. The family's new-entry history policy (8 years) is a human admission decision, not an automatic filter. |
| `data/lfs/purpose.csv` | Columns: `name,due,desired,monthly_plan`. Use ISO dates (YYYY-MM-DD), target amount and monthly amount in rupees. Use `0` for no monthly funding in a finite-target Purpose (do not leave the monthly field blank). Open-ended Purposes may leave due/desired blank. A new Purpose may have no holdings; a positive dated target needs capital or planned monthly funding. Formation supports analytical horizons of at least 3 years. |

If the scope includes unheld funds, ensure their NAV histories are available and current using [NAV coverage for additional funds](#nav-coverage-for-additional-funds). LPS valuation fetches NAV history for active holdings only.

Run the complete family Formation (the expensive step):

```bash
python -m lfs.runner --as-of "$AS_OF" --workers 2
```

Two workers is a starting point, not a fixed requirement. Wait for completion. Check `data/lfs/purpose_summaries.csv`: exactly one selected FINAL Composition (funds and weights) for every active Purpose, all at `AS_OF`. A sole surviving Composition is valid. For detail, see `output/goals/<Purpose>/final_<Purpose>_summary.csv`.

**Stop if any Purpose has no valid FINAL.** Do not edit the summary or change the selection. From now until LTS completes, do not change the book, NAV evidence, Fund scope or Purpose targets outside the review.

## 4. Review the allocation with the family (Purpose Staging)

Initialize once:

```bash
python -m lfs.review_runner init --as-of "$AS_OF"
```

Open `output/purpose_staging/<AS_OF>/` (replace the date in the path). Focus on:

| File | Read or edit? |
|---|---|
| `purpose_review_latest.csv` | Read the whole-family capital, monthly contribution, selected Formation, required annual return and Achievability. |
| `purpose_review_delta_latest.csv` | Read what changed since the previous turn. |
| `simulation_input_latest.csv` | **Edit this file** to propose the next turn. Keep the header. |

Achievability compares required return with observed historical evidence; it is not a promise of achieving the goal. A rate of `0.10` means 10%; a change of `2` percentage points means 10% to 12%. `within_observed_terrain` is within observed evidence; `beyond_observed_terrain` needs attention; `insufficient_evidence` is unknown; `not_applicable` means no finite goal comparison.

If the family wants to change funding, edit the next-turn CSV. Two independent common pools hold released capital and monthly SIP (systematic investment plan) commitments.

| Column | Enter |
|---|---|
| `purpose` | Existing Purpose name. |
| `value` | Revised **lower or unchanged** capital in rupees; blank means unchanged. |
| `monthly_plan` | Revised **lower or unchanged** monthly amount; blank means unchanged. |
| `capital_acquire_pct` | Percentage of available capital pool to acquire (0–100). Blank means zero. |
| `sip_acquire_pct` | Percentage of available monthly SIP pool to acquire (0–100). Blank means zero. |

Each pool's acquisition percentages must sum to at most 100. Percentages share the pool available after this turn's releases and new contributions. A remainder carries to the next turn. Never increase capital directly or edit other generated files.

Example only: if Purpose A has ₹100,000 and ₹5,000/month, reduce it to ₹80,000 and ₹4,000/month, assigning 100% of both available pools to Purpose B:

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

Those flags are **total extra commitments for this annual review**, not amounts added repeatedly. Omit to keep the old total, use zero to revoke it if the released pools can cover the reduction. Allocate new resources through the same percentage columns.

Inspect the updated review, changes and the two pool balances printed in Terminal. Discuss needs with the family, then edit the new template and run another turn if necessary. To undo a financial decision, make a compensating turn; do not replace state with an old snapshot.

When taking a break, keep the workspace. Resume by inspecting the last completed turn, not INIT or another TURN:

```bash
python -m lfs.review_runner review --as-of "$AS_OF"
```

## 5. Commit the family's approved funding

Only when the family approves the complete review **and both pool balances are zero**:

```bash
python -m lfs.review_runner commit --as-of "$AS_OF"
```

Check that `data/lfs/reviewed_capital.json` is marked `COMMITTED` for the correct date, `data/lfs/purpose.csv` contains the accepted monthly commitments, and the selected FINAL is unchanged. This commits funding intent, not actual holdings. A missing or `PREPARING` publication is not valid.

## 6. LTS — Prepare the transition

Ensure the old transition orders have been resolved or explicitly retired and archived (Step 1). Update the applicable scheme purchase rules with current, verified source information; see [Purchase rules](#purchase-rules).

```bash
python -m lts.runner --as-of "$AS_OF"
```

Review these files before approving the proposal:

| File in `data/lts/` | What it tells us |
|---|---|
| `materialized_transition_slices.csv` | Which existing units stay, change Purpose, or need redemption; locked units must stay. |
| `cascade_review.csv` | Why immediate allocation differs from nominal FINAL weights. |
| `execution_playbook.csv` | Planned redemption and reinvestment, with an order ID for each line. |
| `additional_investment_plan.csv` (if extra capital) | How to invest new lump-sum money. |
| `monthly_sip_plan.csv` (if monthly budget) | Complete revised monthly SIP plan, not extra SIP alone. Compare with existing mandates. |
| `tax_preflight_report.txt` | Estimated tax impact for planning and reserving funds; not actual tax assessed or paid. |
| `manifest.json` | Totals, source/artifact hashes and purchase-rule checks. |

Confirm that all current units and value are accounted for, locked units are not proposed for sale, the playbook agrees with `data/lps/transition_manifest.json`, and the separate new-money and monthly budgets match the committed amounts. New money and monthly SIP are split equally between Amma and Appanna, subject to paise rounding. Review intended folios: `NEW_FOLIO_...` is only a placeholder.

**REVIEW_REQUIRED or unknown purchase rules are not approval.** Check actual scheme rules and cash amounts before any external instruction. The tax estimate currently uses a fixed FY 2026–27 report and model assumptions; verify applicable year, tax rules, actual costs and gains independently before relying on it. The file remains durable for planning.

Save the reviewed plan and copy the exact **LTS review manifest SHA-256** printed by Terminal. Accept fully retained Purpose attribution only after family approval and before executing or importing any new CAS:

```bash
python -m lps.runner --as-of "$AS_OF" --accept-retained REVIEWED_MANIFEST_SHA256
```

Replace `REVIEWED_MANIFEST_SHA256` with the printed 64-character hash. This establishes internally accepted slices for fully retained holdings without selling anything. Holdings awaiting redemption are deferred. Do not rerun LTS against the old review after acceptance, because the factual Position file has changed.

## 7. External execution and reconciliation

The authorized account holders execute the approved plan outside Lakshya:

- Use the actual units to redeem, actual cash proceeds and permitted amounts. Use the intended dedicated folio per investor, Purpose and fund; record the real folio for a new purchase. Resolve exceptions before executing the affected lines.
- Keep order IDs and actual transaction evidence for both legs. Reinvestment may happen in tranches. Extra lump-sum investments and monthly SIPs are separate from redemption orders; do not add them to the redemption settlement map.
- Compare the revised recurring plan with existing SIP mandates; establish, change or stop them as needed, not duplicate them.

For later observations, obtain updated full-history CAS files for each affected investor, set `AS_OF` to that new **observation** date, and repeat Step 2's import commands. Do not clean `output/`.

In `data/lps/settlement_mapping.csv`, link actual purchases to the original order IDs using actual CAS values:

```csv
order_id,actual_folio,actual_units,actual_amount,settled_date,leg
EXAMPLE,FOLIO1,40,20000,2026-10-05,REDEEM
EXAMPLE,FOLIO2,90,19800,2026-10-06,PURCHASE
EXAMPLE,,,,,CLOSE
```

The example is fictitious; keep the existing header and use real order IDs, positive magnitudes, recorded transaction dates and amounts. `REDEEM` rows are needed when automatic linkage is ambiguous; blank amount is allowed if a redemption amount was not recorded. One order may have several rows per leg. Add `CLOSE` only after all planned redemption units were observed, purchases verified and the human reviewed all differences. Do not add the same actual transaction twice.

After saving the mapping, run:

```bash
python -m lps.runner --as-of "$AS_OF"
```

Check printed progress: `PENDING`, `PARTIAL`, `FULFILLED` (fully redeemed, not closed), or `SETTLED` (verified purchase and explicit closure). Review discrepancies; recorded redemption minus purchase is not automatically tax, charges or cash. LPS establishes actual units only from the CAS and can accept an unassigned new holding automatically when its entire history matches the reviewed purchase lineage. Resolve any other attribution through the review below.

## 8. Finish and preserve

Make a private dated archive of `data/` including the acceptance receipts, the original source PDFs, and the accepted plans and later settlement evidence. Record the review date and code revision. Version accepted durable outcomes in the family's private history, at the approved-plan boundary and after actual reconciliation. If using local Git, check that no unrelated paths are staged, then review the intended changes before committing:

```bash
git status --short
git add data/
git diff --cached --stat
git diff --cached
git commit -m "Archive reviewed Lakshya outcomes"
```

Only commit after reviewing the staged contents. The ignored acceptance receipts belong in the private backup, not the public repository. Never push private records to a public repository.

A completed Purpose is removed from `purpose.csv` only after observing actual consumption, accepting redistribution of any remaining units, and explicitly releasing/reallocating its monthly SIP. Use ordinary review and attribution; Retirement can receive surplus if the family chooses. Never delete a goal just to erase its holdings.

Once all required evidence is preserved, completed `output/` can be discarded at the start of the next annual sequence. No old transient outputs are needed then.

---

## When something needs attention

### Resolve attribution

Only use these commands when LPS reports an ambiguous allocation. A review CSV describes the complete observed units of each affected holding, not just changes. Keep investor, folio, ISIN and the observation hash unchanged; assign positive units to unique canonical `slice-N` rows and declared Purposes, conserving the printed observed unit total. Do not hand-edit Positions.

**Changed shared holding blocks a CAS import:** for the affected investor, request a review CSV, edit it and retry the same CAS import with the reviewed file. Example for Amma:

```bash
python -m lps.cas_import.runner input/Amma_CAS.pdf --investor Amma --as-of "$AS_OF" --review-output output/amma_cas_review.csv
python -m lps.cas_import.runner input/Amma_CAS.pdf --investor Amma --as-of "$AS_OF" --attribution output/amma_cas_review.csv
```

Edit the file **between** the two commands. Use the other investor's filename/label if needed. Both factual files remain unchanged when ambiguous allocation blocks import.

**Unassigned or residual holdings after observation:** generate a review, edit it, then accept:

```bash
python -m lps.runner --as-of "$AS_OF" --review-output output/observed_review.csv
python -m lps.runner --as-of "$AS_OF" --attribution output/observed_review.csv
```

For deliberate redistribution of a particular observed holding, add `--review-holding 'INVESTOR|FOLIO|ISIN'` to the review-generation command, replacing the three identifiers. Multiple holdings can be selected by repeating the option. Review files are not overwritten; use a fresh filename if evidence changed. Accepted allocations have durable private receipts.

### NAV coverage for additional funds

If any scoped fund is not currently held, refresh the approved scope using the existing LPS helper before Formation. Run this from the repository root with the same date:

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

Human-maintained input: `data/lps/purchase_constraints.csv`. Use the scheme/plan ISIN and the actual channel's documented rules for each intended purchase.

```csv
isin,kind,minimum,increment,increment_basis,verified_on,valid_until,source
EXAMPLE,INITIAL,500,100,ZERO,2026-10-01,,Illustrative source only
```

Kinds: `INITIAL` (first purchase), `ADDITIONAL` (later purchase), `MONTHLY_SIP` (each installment). `ZERO` means a multiple of increment at or above minimum; `MINIMUM` means minimum plus multiples of increment. Record real verification date, optional expiry and the source/channel. The example is not a scheme rule.

Check an actual amount at its planned execution date, replacing the example values:

```bash
python -m lts.runner --as-of YYYY-MM-DD --check-investment ISIN INITIAL 700
```

Only `COMPLIANT` passes the recorded amount checks; this does not confirm AMC eligibility or execution approval. Unknown or expired rules, infeasible amounts and the displayed rounding residuals need an explicit decision. Do not silently round up/down or reallocate money.

### Recover from an interruption

| Problem | What to do |
|---|---|
| CAS or ledger problem | Stop all runners. If the paired Transactions/Positions write was interrupted, restore **both** files from the same coherent private pre-import backup, then replay the full CAS and reprice. |
| LFS interrupted with unchanged inputs | Rerun the same LFS command; valid work is reused. If MISSION is complete and FINAL is missing, add `--resume-from mission`. If MISSION needs recomputation and GLOBAL is valid, use `--resume-from global`. |
| Changed as-of, NAV or Fund scope | Start a deliberately fresh analytical workspace after preserving unfinished material; rerun the complete Formation using validated inputs. Do not reuse old results. |
| Changed book/intent during review | Stop. Revalidate LPS and regenerate whole-family FINAL; preserve/move the stale review workspace aside before reinitializing. |
| Review interrupted | Use `review` to inspect/resume the last completed turn. Never replay a turn blindly. A partially written financial commit needs manual recovery from the backup and prior snapshot; ask for help. |
| Commit refuses non-zero pool | Allocate the remaining capital and/or SIP with another reviewed turn. |
| LTS refuses old orders | Resolve or explicitly retire and privately archive old manifest and mapping before replacement. Never bypass the guard or reuse old order IDs. |

**If unsure, stop and ask.** Keep the error, inputs and workspace. Never alter generated hashes, invent missing evidence or bypass a consistency check.

For design decisions and verification, see [Architecture](Lakshya_Architecture.md).
