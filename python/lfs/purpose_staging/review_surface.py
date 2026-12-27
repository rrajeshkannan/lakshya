"""Build the human-facing Purpose review surface for an annual staging review.

This is a presentation/checkpoint layer. It does not alter LFS decisions,
Purpose intent, or staging semantics. It reads the staged Purpose state and
latest FINAL/achievability evidence, then writes a compact review CSV.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from lfs.layout import achievability_path
from lfs.purpose_staging.staging import (
    PURPOSE_FIELDS, _csv_text, _purpose, _read_csv, _summary_rows, _write_csv,
)
from lfs.mission.achievability import required_annual_return
from lfs.mission.models import Purpose
from lfs.reviewed_capital import working_money

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data"

REVIEW_FIELDS = [
    "purpose",
    "staged_capital",
    "desired_amount",
    "monthly_sip",
    "due",
    "horizon_years",
    "selected_composition",
    "selected_formation",
    "comparison_horizon_years",
    "observed_upper_return",
    "required_annual_return",
    "achievability_status",
]

APPROVED_REVIEW_FILENAME = "approved_purpose_review.csv"
APPROVED_FIELDS = [
    "as_of", "purpose", "due", "desired_amount_inr",
    "observed_capital_inr", "approved_capital_inr", "capital_change_inr",
    "monthly_sip_before_inr", "approved_monthly_sip_inr", "monthly_sip_change_inr",
    "analytical_horizon_years", "comparison_horizon_years",
    "required_return_before_pct", "required_return_approved_pct",
    "observed_upper_return_pct", "achievability_before", "achievability_approved",
    "selected_formation",
]


@dataclass(frozen=True)
class FinalEvidence:
    identity: str = ""
    upper: float | None = None
    comparison_horizon: str = ""
    present: bool = False


def _number(raw: str) -> float | None:
    text = str(raw).strip()
    if not text:
        return None
    return float(text)


def _parse_due(raw: str) -> date | None:
    text = raw.strip()
    if not text or text.upper() == "NA":
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return datetime.strptime(text, "%d-%b-%Y").date()


def _floor_years(start: date, due: date) -> int:
    years = due.year - start.year
    try:
        anniversary = start.replace(year=start.year + years)
    except ValueError:
        anniversary = start.replace(year=start.year + years, day=28)
    if anniversary > due:
        years -= 1
    return years


def _format_money(raw: str) -> str:
    value = _number(raw)
    return "" if value is None else f"{value:.2f}"


def _format_formation(identity: str) -> str:
    try:
        _, weights_raw = identity.split("|", 1)
        parts = []
        for token in weights_raw.split(","):
            isin, weight = token.split("=", 1)
            parts.append(f"{isin}:{float(weight) * 100:.0f}%")
        return " | ".join(parts)
    except (ValueError, TypeError):
        return identity


def _final_evidence(data_dir: Path, *, allow_missing: bool = False) -> dict[str, FinalEvidence]:
    """Recover the frozen FINAL identity and its selected MISSION evidence."""
    result = {}
    for row in _summary_rows(data_dir / "lfs"):
        purpose = row.get("purpose", "").strip()
        winner = row.get("primary_winner", "").strip()
        if not purpose or not winner:
            continue
        checkpoint = achievability_path(data_dir.parent / "output", purpose)
        if not checkpoint.is_file():
            if allow_missing:
                # Low-level legacy fixtures can commit without Formation evidence.
                result[purpose] = FinalEvidence(winner)
                continue
            raise FileNotFoundError(f"Achievability checkpoint missing: {checkpoint}")
        matches = [row for row in _read_csv(checkpoint) if row.get("composition") == winner]
        if len(matches) != 1:
            raise ValueError(f"Cannot recover selected achievability evidence for {purpose}")
        match = matches[0]
        result[purpose] = FinalEvidence(
            winner, _number(match.get("observed_upper_return", "")),
            match.get("comparison_horizon_years", ""), True,
        )
    return result


def _assessment(purpose: Purpose, evidence: FinalEvidence, *, calculate: bool = True):
    """Interpret the existing required-return model against frozen MISSION evidence."""
    if not purpose.has_achievability:
        return None, "not_applicable"
    if purpose.is_unfunded:
        return None, "unfunded"
    required = required_annual_return(purpose, allow_unfunded=True) if calculate else None
    if required is None or evidence.upper is None:
        return required, "insufficient_evidence"
    return required, (
        "within_observed_terrain" if required <= evidence.upper else "beyond_observed_terrain"
    )


def _rate(value: float | None, *, percent: bool = False) -> str:
    if value is None:
        return ""
    return f"{value * 100:.6f}" if percent else f"{value:.10f}"


def approved_review_csv(as_of: str, *, data_dir: Path, before: dict, staged: dict,
                        current: dict, target: dict, allow_missing: bool = False) -> str:
    """Project validated pre-commit intent and exact TARGET, never edit financial state.

    A report is a dated human-readable view. Its rounded money and percentage
    values cannot authorize LTS; reviewed_capital.json remains authoritative.
    """
    boundary = date.fromisoformat(as_of)
    evidence = _final_evidence(data_dir, allow_missing=allow_missing)
    rows = []
    for name, row in sorted(staged.items()):
        final = evidence[name]
        old = replace(_purpose(before[name], boundary), capital=float(current[name]))
        approved = replace(_purpose(row, boundary), capital=float(target[name]))
        required_before, status_before = _assessment(old, final, calculate=final.present)
        required_after, status_after = _assessment(approved, final, calculate=final.present)
        old_sip = working_money(before[name]["monthly_plan"] or "0")
        new_sip = working_money(row["monthly_plan"] or "0")
        rows.append({
            "as_of": as_of, "purpose": name, "due": row["due"],
            "desired_amount_inr": f"{Decimal(row['desired']):.2f}" if row["desired"].strip() else "",
            "observed_capital_inr": f"{current[name]:.2f}",
            "approved_capital_inr": f"{target[name]:.2f}",
            "capital_change_inr": f"{target[name] - current[name]:.2f}",
            "monthly_sip_before_inr": f"{old_sip:.2f}",
            "approved_monthly_sip_inr": f"{new_sip:.2f}",
            "monthly_sip_change_inr": f"{new_sip - old_sip:.2f}",
            "analytical_horizon_years": approved.analytical_horizon_years,
            "comparison_horizon_years": final.comparison_horizon if approved.has_achievability else "",
            "required_return_before_pct": _rate(required_before, percent=True),
            "required_return_approved_pct": _rate(required_after, percent=True),
            "observed_upper_return_pct": _rate(final.upper, percent=True) if approved.has_achievability else "",
            "achievability_before": status_before,
            "achievability_approved": status_after,
            "selected_formation": _format_formation(final.identity),
        })
    return _csv_text(APPROVED_FIELDS, rows)


def refresh_review_surface(as_of: str, *, data_dir: Path = DATA_DIR, normalize_staged: bool = True) -> Path:
    date.fromisoformat(as_of)
    directory = data_dir.parent / "output" / "purpose_staging" / as_of
    staged_path = directory / "purposes_staged.csv"
    rows = _read_csv(staged_path)
    if not rows or set(rows[0]) != set(PURPOSE_FIELDS):
        raise ValueError(f"Staged Purpose file has an unexpected column layout: {staged_path}")

    evidence = _final_evidence(data_dir)
    review_rows: list[dict[str, str]] = []
    normalized_rows: list[dict[str, str]] = []
    as_of_date = date.fromisoformat(as_of)

    for row in rows:
        current = _number(row["value"])
        target = _number(row["desired"])
        monthly = _number(row["monthly_plan"])
        if current is None:
            raise ValueError(f"Missing staged capital for {row['name']}")
        due = _parse_due(row["due"])
        horizon = "" if due is None else str(_floor_years(as_of_date, due))
        final = evidence.get(row["name"], FinalEvidence())
        purpose = Purpose(
            name=row["name"], due=due, capital=current, desired_target=target,
            monthly_contribution=monthly, horizon_years=int(horizon) if horizon else None,
        )
        required, status = _assessment(purpose, final)

        normalized_rows.append({
            "name": row["name"],
            "due": row["due"],
            "value": _format_money(row["value"]),
            "desired": _format_money(row["desired"]),
            "monthly_plan": _format_money(row["monthly_plan"]),
        })
        review_rows.append({
            "purpose": row["name"],
            "staged_capital": f"{current:.2f}",
            "desired_amount": "" if target is None else f"{target:.2f}",
            "monthly_sip": "" if monthly is None else f"{monthly:.2f}",
            "due": row["due"],
            "horizon_years": horizon,
            "selected_composition": final.identity,
            "selected_formation": _format_formation(final.identity),
            "comparison_horizon_years": final.comparison_horizon if purpose.has_achievability else "",
            "observed_upper_return": _rate(final.upper) if purpose.has_achievability else "",
            "required_annual_return": _rate(required),
            "achievability_status": status,
        })

    if normalize_staged:
        _write_csv(staged_path, PURPOSE_FIELDS, normalized_rows)
    output = directory / "purpose_review_latest.csv"
    _write_csv(output, REVIEW_FIELDS, review_rows)
    return output



def write_review_delta(latest: Path, destination: Path, *, previous: list[dict[str, str]] | None) -> Path:
    """Explain the change in required return since the previous completed turn.

    Rates in the source are decimal fractions. Report differences in
    percentage points, without claiming a probability of achieving a goal.
    Blank evidence stays blank. INIT is a baseline, not a fabricated change.
    """
    current = {row["purpose"]: row for row in _read_csv(latest)}
    prior = {} if previous is None else {row["purpose"]: row for row in previous}
    if previous is not None and set(prior) != set(current):
        raise ValueError("Purpose coverage changed between review turns.")
    fields = [
        "purpose", "previous_capital", "capital", "previous_monthly_sip", "monthly_sip",
        "previous_required_annual_return", "required_annual_return",
        "required_return_change_pp", "change_in_required_return", "previous_achievability_status",
        "achievability_status", "selected_composition",
    ]
    rows = []
    for name, row in current.items():
        old = prior.get(name, {})
        before, after = old.get("required_annual_return", ""), row["required_annual_return"]
        delta, direction = "", "baseline" if previous is None else "not_comparable"
        if before and after:
            change = (Decimal(after) - Decimal(before)) * 100
            delta = format(change, "f")
            direction = "decreased" if change < 0 else "increased" if change > 0 else "unchanged"
        rows.append({
            "purpose": name,
            # Older completed snapshots retain their original presentation schema.
            "previous_capital": old.get("staged_capital", old.get("current_corpus", "")),
            "capital": row["staged_capital"],
            "previous_monthly_sip": old.get("monthly_sip", ""),
            "monthly_sip": row["monthly_sip"],
            "previous_required_annual_return": before,
            "required_annual_return": after,
            "required_return_change_pp": delta,
            "change_in_required_return": direction,
            "previous_achievability_status": old.get("achievability_status", ""),
            "achievability_status": row["achievability_status"],
            "selected_composition": row["selected_composition"],
        })
    _write_csv(destination, fields, rows)
    return destination
