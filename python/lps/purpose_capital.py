"""LPS projection of accepted Position capital by Purpose."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Iterable, Mapping

from core.hashing import sha256_file
from lps.position_persistence import read_positions
from lps.transaction_persistence import read_transactions
from lps.valuator import reprice_positions


REQUIRED_POSITION_FIELDS = {
    "investor",
    "folio",
    "isin",
    "units",
    "nav",
    "market_value",
    "purpose",
}
OPTIONAL_POSITION_FIELDS = {"slice"}


def exact_purpose_capital_from_positions(path: Path) -> dict[str, Decimal]:
    """Aggregate valued Positions into Purpose capital.

    Only established Positions with an accepted Purpose and market value
    contribute. Unattributed Positions remain visible to LPS but are not
    silently assigned to a Purpose.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or ())
        accepted = REQUIRED_POSITION_FIELDS | OPTIONAL_POSITION_FIELDS
        if not REQUIRED_POSITION_FIELDS <= fields <= accepted:
            raise ValueError("Positions file has an unexpected column layout.")

        result: dict[str, Decimal] = {}
        for row in reader:
            units = Decimal(row["units"])
            if not units.is_finite() or units < 0:
                raise ValueError("Invalid Position units in capital evidence.")
            if units == 0:
                continue
            purpose = row["purpose"].strip()
            market_value = row["market_value"].strip()
            if not purpose:
                continue
            if not market_value:
                raise ValueError(
                    f"Position assigned to Purpose {purpose!r} has no market value: "
                    f"{row['investor']}/{row['folio']}/{row['isin']}"
                )
            value = Decimal(market_value)
            if not value.is_finite() or value < 0:
                raise ValueError(f"Invalid market value for Position: {row}")
            result[purpose] = result.get(purpose, Decimal("0")) + value

    return dict(sorted(result.items()))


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
    as_of: date, *, positions_path: Path, transactions_path: Path, nav_dir: Path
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
    if len({p.id.key for p in positions}) != len(positions):
        raise ValueError("Duplicate established Position identity.")
    if any(not p.units.is_finite() or p.units < 0 for p in positions):
        raise ValueError("Invalid established Position units.")
    if any(t.units is not None and not t.units.is_finite() for t in transactions):
        raise ValueError("Invalid Transaction units.")
    if any(t.transaction_date > as_of and t.units for t in transactions):
        raise ValueError("Current book includes later unit-bearing Transactions; use a common current review date, not a historical Position reconstruction.")
    if any(p.units and not (p.purpose or "").strip() for p in positions):
        raise ValueError("Active holding has no accepted Purpose attribution.")
    # Validate current physical balances without reconstructing historical
    # Positions. Attribution and Slice quantities remain exactly as accepted.
    from collections import defaultdict
    current = defaultdict(Decimal)
    ledger = defaultdict(Decimal)
    for p in positions:
        current[(p.id.investor, p.id.folio, p.id.isin)] += p.units
    for t in transactions:
        if t.units:
            ledger[(t.investor, t.folio, t.isin)] += t.units
    if {k: v for k, v in current.items() if v} != {k: v for k, v in ledger.items() if v}:
        raise ValueError("Established Position units disagree with the Transaction ledger.")
    nav_files = {isin: nav_dir / f"{isin}.json" for isin in sorted({p.id.isin for p in positions if p.units})}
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
    capital = exact_purpose_capital_from_positions(positions_path)
    if any(sha256_file(path) != inputs[name] for name, path in sources.items()) or any(sha256_file(path) != nav_hashes[isin] for isin, path in nav_files.items()):
        raise ValueError("LPS observation sources changed during capital projection.")
    return PurposeCapitalObservation(as_of, capital, inputs)


__all__ = ["purpose_capital_from_positions", "exact_purpose_capital_from_positions",
           "complete_purpose_capital", "observe_purpose_capital", "PurposeCapitalObservation"]
