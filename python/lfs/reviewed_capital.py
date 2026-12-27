"""Durable LFS-to-LTS reviewed capital contract; no mutation of LPS."""

from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from pathlib import Path
from typing import Mapping

from core.hashing import sha256_file
from lfs.mission.analytical_inputs import validate_analytical_inputs
from lfs.final.publication import has_formation_provenance
from lps.purpose_capital import complete_purpose_capital, observe_purpose_capital

SCHEMA_VERSION = 3
CENT = Decimal("0.01")
ZERO = Decimal("0")


def reviewed_capital_path(lfs_root: Path) -> Path:
    return lfs_root / "reviewed_capital.json"


def money(value: object) -> Decimal:
    """Require a finite nonnegative monetary amount, without implicit rounding."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid capital amount: {value!r}") from exc
    if not amount.is_finite() or amount < ZERO:
        raise ValueError(f"Invalid capital amount: {value!r}")
    return amount


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def working_money(value: object) -> Decimal:
    amount = money(value)
    if amount != cents(amount):
        raise ValueError("Reviewed capital must be expressed to at most two decimal places.")
    return cents(amount)


def target_capital(
    current: Mapping[str, Decimal], reviewed: Mapping[str, Decimal],
    *, additional_capital: Decimal = ZERO,
) -> dict[str, Decimal]:
    """Translate conserved cent-valued decisions into exact TARGET capital.

    Carry each Purpose's sub-cent valuation remainder where possible. A
    fully released Purpose is exactly zero; any residual from that rule
    is placed on the largest nonzero reviewed allocation (name breaks ties).
    An unchanged allocation exactly reproduces current capital.
    """
    current = complete_purpose_capital(
        {name: money(value) for name, value in current.items()}, reviewed
    )
    reviewed = {name: working_money(value) for name, value in reviewed.items()}
    seed = {name: cents(value) for name, value in current.items()}
    extra = working_money(additional_capital)
    if sum(reviewed.values(), ZERO) != sum(seed.values(), ZERO) + extra:
        raise ValueError("Reviewed capital does not conserve the staging seed plus additional funding.")
    if reviewed == seed and extra == ZERO:
        return dict(current)
    result = {
        name: ZERO if reviewed[name] == ZERO else current[name] + reviewed[name] - seed[name]
        for name in current
    }
    residual = sum(current.values(), ZERO) + extra - sum(result.values(), ZERO)
    positive = [name for name in reviewed if reviewed[name] > ZERO]
    if residual:
        if not positive:
            raise ValueError("No positive reviewed allocation can absorb the valuation residual.")
        recipient = min(positive, key=lambda name: (-reviewed[name], name))
        result[recipient] += residual
    if any(value < ZERO for value in result.values()):
        raise ValueError("Reviewed capital reconciliation produced a negative TARGET.")
    if sum(result.values(), ZERO) != sum(current.values(), ZERO) + extra:
        raise ValueError("TARGET capital does not conserve exact CURRENT capital plus additional funding.")
    return result


def final_summary_names(path: Path, as_of: str) -> set[str]:
    date.fromisoformat(as_of)
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    names = [row.get("purpose", "").strip() for row in rows]
    if not names or "" in names or len(set(names)) != len(names):
        raise ValueError("FINAL summary has missing or duplicate Purposes.")
    if any(row.get("as_of") != as_of or not row.get("primary_winner", "").strip() for row in rows):
        raise ValueError("FINAL summary is incomplete or has a different as-of boundary.")
    return set(names)


def load_reviewed_capital(
    path: Path, *, as_of: str, purposes_path: Path, positions_path: Path,
    summary_path: Path, current: Mapping[str, Decimal],
    transactions_path: Path | None = None, fund_scope_path: Path | None = None,
    require_formation_evidence: bool = False,
) -> dict[str, Decimal]:
    """Validate the committed review against exact source bytes and economics."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or type(payload.get("schema_version")) is not int or payload["schema_version"] not in (1, 2, SCHEMA_VERSION):
        raise ValueError("Unsupported reviewed capital contract.")
    if payload.get("status") != "COMMITTED":
        raise ValueError("Reviewed capital publication is incomplete; do not proceed.")
    if payload.get("as_of") != as_of:
        raise ValueError("Reviewed capital as-of differs from the transition boundary.")
    revision = payload.get("working_revision")
    if type(revision) is not int or revision < 0:
        raise ValueError("Invalid reviewed capital revision.")
    for key, source in (
        ("positions_sha256", positions_path),
        ("purpose_intent_sha256", purposes_path),
        ("final_summary_sha256", summary_path),
    ):
        if payload.get(key) != sha256_file(source):
            raise ValueError(f"Reviewed capital provenance mismatch: {key}.")
    data_dir = path.parent.parent
    if payload["schema_version"] == SCHEMA_VERSION:
        evidence = payload.get("formation_evidence")
        if not isinstance(evidence, dict):
            raise ValueError("Missing committed Formation evidence; repeat Formation and review.")
        validate_analytical_inputs(evidence.get("analytical_inputs"), as_of=as_of,
            scope_path=fund_scope_path or data_dir/"lps"/"funds_in_scope.csv", nav_dir=data_dir/"nav")
        observed = observe_purpose_capital(date.fromisoformat(as_of),
            positions_path=positions_path, transactions_path=transactions_path or data_dir/"lps"/"transactions.csv",
            nav_dir=data_dir/"nav")
        if evidence.get("lps_source_hashes") != observed.source_hashes:
            raise ValueError("Reviewed capital provenance mismatch: LPS Formation sources.")
    elif require_formation_evidence or has_formation_provenance(data_dir):
        raise ValueError("Committed review lacks complete Formation evidence; repeat Formation and review.")
    names = final_summary_names(summary_path, as_of)
    current = complete_purpose_capital(current, names)
    reviewed = payload.get("reviewed_capital")
    recorded = payload.get("target_capital")
    if not isinstance(reviewed, dict) or not isinstance(recorded, dict):
        raise ValueError("Missing reviewed or TARGET capital.")
    if set(reviewed) != names or set(recorded) != names:
        raise ValueError("Reviewed and TARGET Purpose coverage differs from FINAL.")
    extra = ZERO
    if payload["schema_version"] >= 2:
        extra = working_money(payload.get("additional_capital"))
        baseline_sip = working_money(payload.get("initial_monthly_sip"))
        extra_sip = working_money(payload.get("additional_monthly_sip"))
        with purposes_path.open(newline="", encoding="utf-8") as handle:
            intent = list(csv.DictReader(handle))
        if {row["name"].strip() for row in intent} != names or len(intent) != len(names):
            raise ValueError("Reviewed monthly funding Purpose coverage differs.")
        committed_sip = sum((working_money(row["monthly_plan"].strip() or "0") for row in intent), ZERO)
        if committed_sip != baseline_sip + extra_sip:
            raise ValueError("Committed monthly SIP does not conserve the reviewed funding budget.")
    # Reconstruct the exact TARGET from verified observations and the reviewed funding,
    # rather than treating the published TARGET values as editable instructions.
    calculated = target_capital(current, reviewed, additional_capital=extra)
    if {name: money(value) for name, value in recorded.items()} != calculated:
        raise ValueError("Recorded TARGET capital does not match the reviewed allocation.")
    return calculated
