"""LPS projection of accepted Position capital by Purpose."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Collection, Iterable, Mapping

from core.hashing import sha256_file
from lps.funds_in_scope import validate_scope_covers_positions
from lps.position_persistence import read_positions
from lps.positions import Position, validate_physical_book
from lps.transaction_persistence import read_transactions
from lps.valuator import reprice_positions


def aggregate_purpose_capital(positions: Iterable[Position]) -> dict[str, Decimal]:
    """Project exact accepted active capital; no I/O or historical replay."""
    result: dict[str, Decimal] = {}
    for position in positions:
        if not position.units.is_finite() or position.units < 0:
            raise ValueError("Invalid Position units in capital evidence.")
        if not position.units:
            continue
        purpose = (position.purpose or "").strip()
        if not purpose:
            continue
        value = position.market_value
        if value is None:
            raise ValueError(f"Position assigned to Purpose {purpose!r} has no market value: {position.id.key}")
        if not value.is_finite() or value < 0:
            raise ValueError(f"Invalid market value for Position: {position.id.key}")
        result[purpose] = result.get(purpose, Decimal("0")) + value
    return dict(sorted(result.items()))


def exact_purpose_capital_from_positions(path: Path) -> dict[str, Decimal]:
    """Canonical CSV is I/O only; object aggregation has one implementation."""
    return aggregate_purpose_capital(read_positions(path))


def purpose_capital_from_positions(path: Path) -> dict[str, float]:
    """Convert exact observed capital for floating-point analytical consumers."""
    return {purpose: float(value) for purpose, value in exact_purpose_capital_from_positions(path).items()}


def complete_purpose_capital(
    observed: Mapping[str, Decimal], purpose_names: Iterable[str]
) -> dict[str, Decimal]:
    """Project sparse observed capital onto declared active Purpose identities.

    Only the absence of a Position is zero. Invalid observed amounts are not
    defaulted, and orphaned active allocations must be resolved explicitly.
    """
    names = set(purpose_names)
    if not names or "" in names:
        raise ValueError("Declared Purpose coverage must be nonempty.")
    extra = set(observed) - names
    if extra:
        raise ValueError(f"Observed capital belongs to undeclared Purposes: {sorted(extra)}")
    for name, value in observed.items():
        if not value.is_finite() or value < 0:
            raise ValueError(f"Invalid observed capital for Purpose: {name}")
    return {name: observed.get(name, Decimal("0")) for name in sorted(names)}


@dataclass(frozen=True)
class PurposeCapitalObservation:
    as_of: date
    capital: dict[str, Decimal]
    source_hashes: dict[str, str]


def observe_purpose_capital(
    as_of: date, *, positions_path: Path, transactions_path: Path, nav_dir: Path,
    scope_isins: Collection[str] | None = None,
) -> PurposeCapitalObservation:
    """Validate and project the latest established book for an annual review.

    T is a valuation alignment boundary, not an attribution-effective date.
    Do not reconstruct historical units or consult attribution history.
    The stored book must already agree with valuation at T; otherwise LPS
    must be run before LFS. Never silently produce a second economic book.
    """
    sources = {"positions_sha256": positions_path, "transactions_sha256": transactions_path}
    inputs = {name: sha256_file(path) for name, path in sources.items()}
    positions = read_positions(positions_path)
    transactions = read_transactions(transactions_path)
    if any(t.transaction_date > as_of and t.units for t in transactions):
        raise ValueError("Current book includes later unit-bearing Transactions; use a common current review date, not a historical Position reconstruction.")
    if any(p.units and not (p.purpose or "").strip() for p in positions):
        raise ValueError("Active holding has no accepted Purpose attribution.")
    validate_physical_book(positions, transactions)
    active_isins = {p.id.isin for p in positions if p.units > 0}
    if scope_isins is not None:
        validate_scope_covers_positions(scope_isins, active_isins)
    nav_files = {isin: nav_dir / f"{isin}.json" for isin in sorted(active_isins)}
    nav_hashes = {isin: sha256_file(path) for isin, path in nav_files.items()}
    inputs["nav_inputs_sha256"] = sha256(
        "\n".join(f"{isin}:{digest}" for isin, digest in nav_hashes.items()).encode()
    ).hexdigest()
    checked = reprice_positions(positions, as_of=as_of, nav_dir=nav_dir)
    for stored, expected in zip(positions, checked, strict=True):
        if stored.units and (
            stored.nav is None or not stored.nav.is_finite() or stored.nav <= 0
            or stored.market_value is None or not stored.market_value.is_finite()
            or stored.market_value < 0 or stored.nav != expected.nav
            or stored.market_value != expected.market_value
        ):
            raise ValueError("Established book is not valued at the requested boundary; run LPS valuation first.")
    capital = aggregate_purpose_capital(positions)
    if any(sha256_file(path) != inputs[name] for name, path in sources.items()) or any(sha256_file(path) != nav_hashes[isin] for isin, path in nav_files.items()):
        raise ValueError("LPS observation sources changed during capital projection.")
    return PurposeCapitalObservation(as_of, capital, inputs)


__all__ = ["aggregate_purpose_capital", "purpose_capital_from_positions", "exact_purpose_capital_from_positions",
           "complete_purpose_capital", "observe_purpose_capital", "PurposeCapitalObservation"]
