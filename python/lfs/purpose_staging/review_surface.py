"""Build the human-facing Purpose review surface for an annual staging review.

This is a presentation/checkpoint layer. It does not alter LFS decisions,
Purpose intent, or staging semantics. It reads the staged Purpose state and
latest FINAL/achievability evidence, then writes a compact review CSV.
"""
from __future__ import annotations

import csv
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
from pathlib import Path

from lfs.layout import achievability_path
from lfs.purpose_staging.staging import _summary_rows
from lfs.mission.achievability import required_annual_return
from lfs.mission.models import Purpose

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data"

REVIEW_FIELDS = [
    "purpose",
    "current_corpus",
    "target_corpus",
    "gap_today",
    "monthly_sip",
    "due",
    "horizon_years",
    "selected_composition",
    "selected_formation",
    "observed_terrain",
    "required_annual_return",
    "achievability_status",
]

PURPOSE_FIELDS = ["name", "due", "value", "desired", "monthly_plan"]


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8")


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


def _final_evidence(data_dir: Path, as_of: str) -> dict[str, tuple[str, float | None]]:
    """Recover selected FINAL formation and optional achievability terrain.

    Some open-ended Purposes have no target/due-date achievability calculation,
    so their checkpoint can legitimately have no observed upper return. The
    selected formation remains valid evidence; absence of an achievability
    return must not make the review surface fail.
    """
    review_dir = data_dir / "lfs"
    output_dir = data_dir.parent / "output"
    result: dict[str, tuple[str, float | None]] = {}
    for row in _summary_rows(review_dir):
        purpose = row.get("purpose", "").strip()
        winner = row.get("primary_winner", "").strip()
        if not purpose or not winner:
            continue
        checkpoint = achievability_path(output_dir, purpose)
        if not checkpoint.is_file():
            raise FileNotFoundError(f"Achievability checkpoint missing: {checkpoint}")
        matches = [row for row in _read_csv(checkpoint) if row.get("composition") == winner]
        if len(matches) != 1:
            raise ValueError(f"Cannot recover selected achievability evidence for {purpose}")
        upper = _number(matches[0].get("observed_upper_return", ""))
        result[purpose] = (winner, upper)
    return result


def refresh_review_surface(as_of: str, *, data_dir: Path = DATA_DIR, normalize_staged: bool = True) -> Path:
    date.fromisoformat(as_of)
    directory = data_dir.parent / "output" / "purpose_staging" / as_of
    staged_path = directory / "purposes_staged.csv"
    rows = _read_csv(staged_path)
    if not rows or set(rows[0]) != set(PURPOSE_FIELDS):
        raise ValueError(f"Staged Purpose file has an unexpected column layout: {staged_path}")

    evidence = _final_evidence(data_dir, as_of)
    review_rows: list[dict[str, str]] = []
    normalized_rows: list[dict[str, str]] = []
    as_of_date = date.fromisoformat(as_of)

    for row in rows:
        current = _number(row["value"])
        target = _number(row["desired"])
        monthly = _number(row["monthly_plan"])
        if current is None:
            raise ValueError(f"Missing current corpus for {row['name']}")
        due = _parse_due(row["due"])
        horizon = "" if due is None else str(_floor_years(as_of_date, due))
        gap = "" if target is None else f"{current - target:.2f}"

        winner, upper = evidence.get(row["name"], ("", None))
        required_text = ""
        terrain = ""
        status = "not_applicable"
        if target is not None and due is not None:
            purpose = Purpose(
                name=row["name"],
                due=due,
                capital=current,
                desired_target=target,
                monthly_contribution=monthly,
                horizon_years=int(horizon),
            )
            required = required_annual_return(purpose, allow_unfunded=True)
            if purpose.is_unfunded:
                status = "unfunded"
                terrain = "positive target has no capital or monthly funding"
            elif required is not None:
                required_text = f"{required:.10f}"
                if upper is not None:
                    terrain = "observed terrain demonstrated by selected FINAL formation"
                    status = (
                        "within_observed_terrain"
                        if required <= upper
                        else "beyond_observed_terrain"
                    )
                else:
                    terrain = "insufficient FINAL formation evidence"
                    status = "insufficient_evidence"

        normalized_rows.append({
            "name": row["name"],
            "due": row["due"],
            "value": _format_money(row["value"]),
            "desired": _format_money(row["desired"]),
            "monthly_plan": _format_money(row["monthly_plan"]),
        })
        review_rows.append({
            "purpose": row["name"],
            "current_corpus": f"{current:.2f}",
            "target_corpus": "" if target is None else f"{target:.2f}",
            "gap_today": gap,
            "monthly_sip": "" if monthly is None else f"{monthly:.2f}",
            "due": row["due"],
            "horizon_years": horizon,
            "selected_composition": winner,
            "selected_formation": _format_formation(winner),
            "observed_terrain": terrain,
            "required_annual_return": required_text,
            "achievability_status": status,
        })

    if normalize_staged:
        _write_csv(staged_path, PURPOSE_FIELDS, normalized_rows)
    output = directory / "purpose_review_latest.csv"
    _write_csv(output, REVIEW_FIELDS, review_rows)
    return output



def write_review_delta(latest: Path, destination: Path, *, previous: Path | None) -> Path:
    """Explain the change in required return since the previous completed turn.

    Rates in the source are decimal fractions. Report differences in
    percentage points, without claiming a probability of achieving a goal.
    Blank evidence stays blank. INIT is a baseline, not a fabricated change.
    """
    current = {row["purpose"]: row for row in _read_csv(latest)}
    prior = {} if previous is None else {row["purpose"]: row for row in _read_csv(previous)}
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
            "previous_capital": old.get("current_corpus", ""),
            "capital": row["current_corpus"],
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
