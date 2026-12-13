"""LPS-owned read-only capital observation at a requested boundary."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Mapping, Sequence

from core.hashing import sha256_file
from lps.nav_evidence import NavEvidenceStore
from lps.position_persistence import read_positions
from lps.transaction_persistence import read_transactions
from lps.positions import Position, reconstruct_positions
from lps.transactions import Transaction
from lps.valuation import value_positions


def build_positions_as_of(
    transactions: Sequence[Transaction],
    current_positions: Sequence[Position],
    *,
    formation_as_of: date,
    nav_dir: Path,
) -> list[Position]:
    """Form the factual Position snapshot applicable at ``formation_as_of``.

    Units come only from transactions dated on or before the formation
    boundary.  NAV and market value are observed at the same boundary using
    the latest recorded NAV on or before that date.  Purpose attribution is
    carried from the accepted current Position state because LPS does not yet
    persist effective-dated Purpose attribution history.
    """
    through = [
        transaction
        for transaction in transactions
        if transaction.transaction_date <= formation_as_of
    ]
    positions = reconstruct_positions(list(through))

    # At the observation boundary preserve accepted shared Slices instead of
    # collapsing their physical holding to the opening primary slice.
    # Effective-dated historical attribution is still a separate contract.
    groups = {}
    for position in current_positions:
        key = (position.id.investor, position.id.folio, position.id.isin)
        groups.setdefault(key, []).append(position)
    shared = {key: group for key, group in groups.items()
              if len(group) > 1 or group[0].id.slice != "slice-1"}
    later = {(t.investor, t.folio, t.isin) for t in transactions
             if t.transaction_date > formation_as_of and t.units}
    if set(shared) & later:
        raise ValueError("Historical shared-Slice attribution requires effective-dated evidence; do not infer it from the current book.")

    purpose_by_id = {
        position.id: position.purpose
        for position in current_positions
        if position.purpose
    }
    attributed = []
    seen_shared = set()
    for position in positions:
        key = (position.id.investor, position.id.folio, position.id.isin)
        if key in shared:
            group = shared[key]
            if sum((p.units for p in group), start=position.units * 0) != position.units:
                raise ValueError("Shared Slice units differ from the transaction-derived observation.")
            attributed.extend(Position(p.id, p.units, purpose=p.purpose) for p in group)
            seen_shared.add(key)
        else:
            attributed.append(Position(position.id, position.units, purpose=purpose_by_id.get(position.id)))
    if any(p.units for key in set(shared) - seen_shared for p in shared[key]):
        raise ValueError("Shared Slice holding is missing from the historical observation.")


    nav_stores: Mapping[str, NavEvidenceStore] = {
        position.id.isin: NavEvidenceStore(nav_dir / f"{position.id.isin}.json")
        for position in attributed
        if position.units != 0
    }
    return value_positions(attributed, nav_stores, formation_as_of)


@dataclass(frozen=True)
class PurposeCapitalObservation:
    as_of: date
    capital: dict[str, Decimal]
    source_hashes: dict[str, str]


def observe_purpose_capital(
    as_of: date, *, positions_path: Path, transactions_path: Path, nav_dir: Path
) -> PurposeCapitalObservation:
    """Project transaction-derived units and accepted attribution into money.

    Does not mutate LPS or infer past accepted allocations. The legacy
    single-primary-slice case carries current attribution when no known
    later acceptance contradicts it. Historical shared attribution is
    rejected when later unit movements make it ambiguous.
    """
    sources = {"positions_sha256": positions_path, "transactions_sha256": transactions_path}
    inputs = {name: sha256_file(path) for name, path in sources.items()}
    positions = read_positions(positions_path)
    transactions = read_transactions(transactions_path)
    if len({p.id.key for p in positions}) != len(positions):
        raise ValueError("Duplicate accepted Position identity.")
    if any(not p.units.is_finite() or p.units < 0 for p in positions):
        raise ValueError("Invalid accepted Position units.")
    if any(t.units is not None and not t.units.is_finite() for t in transactions):
        raise ValueError("Invalid historical Transaction units.")
    # The current ledger must reconcile before its attribution is trusted.
    from collections import defaultdict
    def physical(p):
        return (p.id.investor, p.id.folio, p.id.isin)
    current_units = defaultdict(Decimal)
    for p in positions:
        current_units[physical(p)] += p.units
    observed_units = {physical(p): p.units for p in reconstruct_positions(transactions) if p.units}
    if {key: value for key, value in current_units.items() if value} != observed_units:
        raise ValueError("Accepted Position units disagree with the Transaction ledger.")
    # Acceptance archives identify known changes to attribution. Do not
    # pretend current attribution predates one of those accepted boundaries.
    archive = positions_path.parent / "attribution_acceptances"
    receipts = sorted(archive.glob("*/acceptance.json"))
    for receipt_path in receipts:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if date.fromisoformat(receipt["as_of"]) > as_of:
            raise ValueError("Requested boundary predates an accepted attribution; use the corresponding archived LPS evidence.")
    inputs["attribution_history_sha256"] = sha256(
        "\n".join(f"{path.parent.name}:{sha256_file(path)}" for path in receipts).encode()
    ).hexdigest()
    isins = sorted({t.isin for t in transactions if t.transaction_date <= as_of and t.units})
    nav_files = {isin: nav_dir / f"{isin}.json" for isin in isins if (nav_dir / f"{isin}.json").is_file()}
    nav_hashes = {isin: sha256_file(path) for isin, path in nav_files.items()}
    inputs["nav_inputs_sha256"] = sha256(
        "\n".join(f"{isin}:{digest}" for isin, digest in nav_hashes.items()).encode()
    ).hexdigest()
    valued = build_positions_as_of(transactions, positions, formation_as_of=as_of, nav_dir=nav_dir)
    capital: dict[str, Decimal] = {}
    for p in valued:
        if not p.units:
            continue
        if not p.purpose or not p.purpose.strip():
            raise ValueError("Observed active holding has no accepted Purpose attribution.")
        if p.units < 0 or p.nav is None or not p.nav.is_finite() or p.nav <= 0 or p.market_value is None or not p.market_value.is_finite() or p.market_value < 0:
            raise ValueError("Invalid valued Position in LPS capital observation.")
        name = p.purpose.strip()
        capital[name] = capital.get(name, Decimal(0)) + p.market_value
    if any(sha256_file(path) != inputs[name] for name, path in sources.items()) or any(sha256_file(path) != nav_hashes[isin] for isin, path in nav_files.items()):
        raise ValueError("LPS observation sources changed during capital projection.")
    return PurposeCapitalObservation(as_of, dict(sorted(capital.items())), inputs)


__all__ = ["PurposeCapitalObservation", "observe_purpose_capital", "build_positions_as_of"]
