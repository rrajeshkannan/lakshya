"""LFS -> LTS Formation Intent projection.

Formation Intent combines the reviewed Purpose state with the selected FINAL
Composition for each Purpose. LPS capital is factual CURRENT; the reviewed
capital allocation is LFS TARGET intent. The committed Purpose file remains
intent-only. Monthly-plan commitment is not folded into the immediate
TARGET capital: it is a forward funding commitment outside the economic
CURRENT -> TARGET capital boundary.
"""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path
from typing import Mapping, Sequence

from lps.positions import Position
from lts.models import FormationIntentRow, TargetFormation
from lts.purpose_allocation import validate_purpose_target_allocation


PURPOSE_FIELDS = {"name", "due", "desired", "monthly_plan"}
POSITION_FIELDS = {
    "investor",
    "folio",
    "isin",
    "units",
    "nav",
    "market_value",
    "purpose",
}
SUMMARY_FIELDS = {"purpose", "primary_winner"}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _purpose_capital_from_positions(
    positions: Sequence[Position],
) -> dict[str, Decimal]:
    result: dict[str, Decimal] = {}
    for position in positions:
        purpose = (position.purpose or "").strip()
        if not purpose:
            continue
        if position.market_value is None:
            raise ValueError(
                f"Position assigned to Purpose {purpose!r} has no market value: "
                f"{position.id.investor}/{position.id.folio}/{position.id.isin}"
            )
        value = position.market_value
        if not value.is_finite() or value < 0:
            raise ValueError(f"Invalid market value for Position: {position.id}")
        result[purpose] = result.get(purpose, Decimal("0")) + value
    return result


def _purpose_capital(positions_path: Path) -> dict[str, Decimal]:
    rows = _read_csv(positions_path)
    fields = set(rows[0]) if rows else set()
    if not rows or not POSITION_FIELDS <= fields <= POSITION_FIELDS | {"slice"}:
        raise ValueError(f"Positions file has an unexpected column layout: {positions_path}")

    result: dict[str, Decimal] = {}
    for row in rows:
        purpose = row["purpose"].strip()
        if not purpose:
            continue
        raw = row["market_value"].strip()
        if not raw:
            raise ValueError(
                f"Position assigned to Purpose {purpose!r} has no market value: "
                f"{row['investor']}/{row['folio']}/{row['isin']}"
            )
        value = Decimal(raw)
        if not value.is_finite() or value < 0:
            raise ValueError(f"Invalid market value for Position: {row}")
        result[purpose] = result.get(purpose, Decimal("0")) + value
    return result


def _purpose_state(purposes_path: Path) -> dict[str, dict[str, str]]:
    rows = _read_csv(purposes_path)
    if not rows or set(rows[0]) != PURPOSE_FIELDS:
        raise ValueError(f"Purpose source has an unexpected column layout: {purposes_path}")

    result: dict[str, dict[str, str]] = {}
    for row in rows:
        name = row["name"].strip()
        if not name or name in result:
            raise ValueError(f"Blank or duplicate Purpose: {name!r}")
        result[name] = row
    return result


def _selected_compositions(summary_path: Path) -> dict[str, str]:
    rows = _read_csv(summary_path)
    if not rows or not SUMMARY_FIELDS.issubset(rows[0]):
        raise ValueError(f"FINAL Purpose summary has an unexpected column layout: {summary_path}")

    result: dict[str, str] = {}
    for row in rows:
        purpose = row["purpose"].strip()
        winner = row["primary_winner"].strip()
        if not purpose or not winner or purpose in result:
            raise ValueError(f"Invalid or duplicate FINAL Purpose summary row: {row}")
        result[purpose] = winner
    return result


def _weights_from_identity(identity: str) -> dict[str, Decimal]:
    try:
        _members, weights_raw = identity.split("|", 1)
    except ValueError as exc:
        raise ValueError(f"Invalid Composition identity: {identity!r}") from exc

    weights: dict[str, Decimal] = {}
    for token in weights_raw.split(","):
        try:
            isin, raw_weight = token.split("=", 1)
        except ValueError as exc:
            raise ValueError(f"Invalid Composition weight token: {token!r}") from exc
        isin = isin.strip()
        if not isin or isin in weights:
            raise ValueError(f"Invalid Composition weights: {identity!r}")
        weight = Decimal(raw_weight)
        if not weight.is_finite() or weight < 0:
            raise ValueError(f"Invalid Composition weight: {token!r}")
        weights[isin] = weight

    if not weights:
        raise ValueError(f"Composition identity has no weights: {identity!r}")
    return weights


def build_formation_intent(
    *,
    purposes_path: Path,
    positions_path: Path,
    purpose_summaries_path: Path,
    current_positions: Sequence[Position] | None = None,
    reviewed_capital: Mapping[str, Decimal] | None = None,
    additional_capital: Decimal = Decimal("0"),
) -> TargetFormation:
    """Build Formation Intent without re-solving FINAL.

    Reviewed capital is the committed LFS TARGET. Without it, this low-level
    builder uses factual CURRENT capital (legacy/no-redistribution only).
    The production runner validates the durable reviewed-capital contract.
    """

    purposes = _purpose_state(purposes_path)
    capital = (
        _purpose_capital_from_positions(current_positions)
        if current_positions is not None
        else _purpose_capital(positions_path)
    )
    if reviewed_capital is not None:
        if set(reviewed_capital) != set(purposes) or set(capital) != set(purposes):
            raise ValueError("Reviewed, CURRENT and intent Purpose coverage differs.")
        if sum(reviewed_capital.values(), Decimal("0")) != sum(capital.values(), Decimal("0")) + additional_capital:
            raise ValueError("Reviewed TARGET does not conserve CURRENT capital plus additional funding.")
        capital = dict(reviewed_capital)
    winners = _selected_compositions(purpose_summaries_path)

    if set(winners) != set(purposes):
        missing = sorted(set(purposes) - set(winners))
        extra = sorted(set(winners) - set(purposes))
        raise ValueError(
            f"Purpose/FINAL mismatch: missing={missing}, extra={extra}"
        )

    rows: list[FormationIntentRow] = []
    for purpose in sorted(purposes):
        if purpose not in capital:
            raise ValueError(f"LPS has no valued Position capital for Purpose: {purpose}")
        for isin, weight in sorted(_weights_from_identity(winners[purpose]).items()):
            rows.append(
                FormationIntentRow(
                    purpose=purpose,
                    isin=isin,
                    target_capital=capital[purpose],
                    target_weight=weight,
                )
            )

    formation = TargetFormation(rows=tuple(rows))
    validate_purpose_target_allocation(formation)
    return formation


__all__ = ["build_formation_intent"]
