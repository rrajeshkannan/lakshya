"""Explicit human acceptance of fully retained physical holdings."""
from __future__ import annotations

import csv
import json
import tempfile
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from shutil import rmtree

from core.hashing import sha256_file
from .position_persistence import read_positions, write_positions
from .positions import Position, PositionId, reconstruct_positions
from .transaction_persistence import read_transactions

ZERO = Decimal("0")


def _key(position: Position) -> tuple[str, str, str]:
    return position.id.investor, position.id.folio, position.id.isin


def _amount(value: str) -> Decimal:
    amount = Decimal(value)
    if not amount.is_finite() or amount < ZERO:
        raise ValueError("Invalid nonnegative amount in retained proposal.")
    return amount


def _replace_positions(destination: Path, source: Path) -> None:
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(source.read_bytes())
    try:
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def promote_retained(
    *, data_root: Path, as_of: date, accepted_manifest_sha256: str
) -> dict:
    """Accept the reviewed proposal under exclusive operator access.

    Archive before/after attribution before atomic replacement. A retry
    can finish the same authorized replacement, but never overwrite a
    subsequently changed book. No Transactions are created.
    """
    lps, lfs, lts = (data_root / name for name in ("lps", "lfs", "lts"))
    positions_path = lps / "positions.csv"
    manifest_path = lts / "manifest.json"
    if sha256_file(manifest_path) != accepted_manifest_sha256:
        raise ValueError("LTS manifest differs from the explicitly accepted hash.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("contract") != "LTS_TRANSITION" or manifest.get("contract_version") != 10:
        raise ValueError("Regenerate a current LTS proposal before accepting attribution.")
    if manifest.get("as_of") != as_of.isoformat() or manifest.get("capital_source") != "reviewed":
        raise ValueError("Acceptance requires the matching as-of and a committed review.")
    sources = {
        "positions": positions_path, "transactions": lps / "transactions.csv",
        "purpose_intent": lfs / "purpose.csv", "final_summary": lfs / "purpose_summaries.csv",
        "reviewed_capital": lfs / "reviewed_capital.json", "fund_scope": lps / "funds_in_scope.csv",
    }
    expected = manifest["source_hashes"]
    if not set(sources) <= set(expected):
        raise ValueError("Acceptance requires complete factual source provenance.")
    for name in set(sources) - {"positions"}:
        if sha256_file(sources[name]) != expected[name]:
            raise ValueError(f"Stale acceptance source: {name}.")
    if not manifest.get("lot_locks_applied"):
        raise ValueError("Acceptance requires the production lot-lock evidence.")
    artifact_names = manifest["artifacts"]
    hashes = manifest["artifact_hashes"]
    if set(hashes) != set(artifact_names) - {"manifest"}:
        raise ValueError("Incomplete proposal artifact provenance.")
    for name, digest in hashes.items():
        filename = artifact_names[name]
        if Path(filename).name != filename or sha256_file(lts / filename) != digest:
            raise ValueError(f"Changed LTS proposal artifact: {name}.")
    slices_path = lts / artifact_names["materialized_transition_slices"]
    archive = lps / "attribution_acceptances" / accepted_manifest_sha256
    current_hash = sha256_file(positions_path)
    if archive.is_dir():
        receipt = json.loads((archive / "acceptance.json").read_text(encoding="utf-8"))
        if (receipt["manifest_sha256"] != accepted_manifest_sha256
                or receipt["before_sha256"] != expected["positions"]
                or sha256_file(archive / "positions_before.csv") != receipt["before_sha256"]
                or sha256_file(archive / "positions_after.csv") != receipt["after_sha256"]
                or sha256_file(archive / "manifest.json") != accepted_manifest_sha256
                or sha256_file(archive / "materialized_transition_slices.csv") != hashes["materialized_transition_slices"]):
            raise ValueError("Acceptance archive provenance mismatch.")
        if current_hash == receipt["after_sha256"]:
            return receipt
        if current_hash != receipt["before_sha256"]:
            raise ValueError("Position book changed since acceptance; do not replay.")
        _replace_positions(positions_path, archive / "positions_after.csv")
        return receipt

    if current_hash != expected["positions"]:
        raise ValueError("Position book changed since LTS planning.")
    with sources["purpose_intent"].open(newline="", encoding="utf-8") as handle:
        purposes = {row["name"].strip() for row in csv.DictReader(handle)}
    positions = read_positions(positions_path)
    if len({p.id.key for p in positions}) != len(positions):
        raise ValueError("Duplicate factual Position identity.")
    active = defaultdict(list)
    for position in positions:
        if not position.units.is_finite() or position.units < ZERO:
            raise ValueError("Invalid factual Position units.")
        if position.units:
            if not position.purpose or position.purpose not in purposes:
                raise ValueError("Unresolved current Purpose attribution.")
            active[_key(position)].append(position)
    transactions = read_transactions(sources["transactions"])
    if any(t.transaction_date > as_of and t.units for t in transactions):
        raise ValueError("Later physical transactions exist; reconcile before accepting.")
    observed = {_key(p): p.units for p in reconstruct_positions(transactions) if p.units}
    if observed != {key: sum((p.units for p in group), ZERO) for key, group in active.items()}:
        raise ValueError("Physical Position units do not match historical Transactions.")
    with slices_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    groups = defaultdict(list)
    for row in rows:
        key = (row["current_investor"], row["current_folio"], row["current_isin"])
        if row["disposition"] not in ("RETAIN", "REDEEM") or row["purpose"] not in purposes:
            raise ValueError("Invalid disposition or Purpose in accepted proposal.")
        if row["disposition"] == "RETAIN" and key != (row["target_investor"], row["target_folio"], row["target_isin"]):
            raise ValueError("A retained slice cannot change physical identity.")
        groups[key].append(row)
    if set(groups) != set(active):
        raise ValueError("Proposal does not cover the observed physical holdings.")

    replacements = {}
    deferred = []
    for key, group in sorted(groups.items()):
        current = active[key]
        units = sum((p.units for p in current), ZERO)
        if sum((_amount(row["units"]) for row in group), ZERO) != units:
            raise ValueError("Proposed slices do not conserve physical units.")
        if any(row["disposition"] == "REDEEM" and _amount(row["units"]) > ZERO for row in group):
            deferred.append({"holding": list(key), "reason": "pending_physical_redemption"})
            continue
        navs = {p.nav for p in current}
        if len(navs) != 1 or None in navs:
            raise ValueError("Retained holding lacks a common observed NAV.")
        nav = next(iter(navs))
        if not nav.is_finite() or nav <= ZERO or any(p.market_value != p.units * nav for p in current):
            raise ValueError("Retained holding has invalid observed valuation.")
        by_slice = {}
        for row in group:
            amount = _amount(row["units"])
            if not amount:
                continue
            if row["disposition"] != "RETAIN" or _amount(row["nav"]) != nav:
                raise ValueError("Retained proposal disagrees with observed NAV.")
            if _amount(row["market_value"]) != amount * nav:
                raise ValueError("Retained proposal disagrees with observed value.")
            slice_name = row["target_slice"]
            purpose = row["purpose"]
            if not slice_name.startswith("slice-") or not slice_name[6:].isdigit() or int(slice_name[6:]) < 1:
                raise ValueError("Invalid target Slice identity.")
            previous, prior_units = by_slice.get(slice_name, (purpose, ZERO))
            if previous != purpose:
                raise ValueError("A Slice cannot serve multiple Purposes.")
            by_slice[slice_name] = (purpose, prior_units + amount)
        if len({purpose for purpose, _ in by_slice.values()}) != len(by_slice):
            raise ValueError("A physical holding has duplicate target Purpose slices.")
        new = [Position(PositionId(*key, slice_name), amount, nav, amount * nav, purpose)
               for slice_name, (purpose, amount) in sorted(by_slice.items())]
        if sum((p.units for p in new), ZERO) != units or sum((p.market_value for p in new), ZERO) != sum((p.market_value for p in current), ZERO):
            raise ValueError("Retained attribution must preserve observed units and value exactly.")
        replacements[key] = new

    # Preserve untouched historical records; the before-book archives
    # superseded Slice identities without keeping conflicting live keys.
    after = [p for p in positions if _key(p) not in replacements]
    after.extend(p for group in replacements.values() for p in group)
    after.sort(key=lambda p: p.id.key)
    archive.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".accept-", dir=archive.parent))
    try:
        (temporary / "positions_before.csv").write_bytes(positions_path.read_bytes())
        write_positions(temporary / "positions_after.csv", after)
        (temporary / "manifest.json").write_bytes(manifest_path.read_bytes())
        (temporary / "materialized_transition_slices.csv").write_bytes(slices_path.read_bytes())
        receipt = {
            "as_of": as_of.isoformat(), "manifest_sha256": accepted_manifest_sha256,
            "before_sha256": current_hash,
            "after_sha256": sha256_file(temporary / "positions_after.csv"),
            "promoted_holdings": len(replacements), "deferred_holdings": deferred,
            "transactions_sha256": expected["transactions"],
        }
        (temporary / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        if sha256_file(temporary / "positions_before.csv") != current_hash or sha256_file(temporary / "manifest.json") != accepted_manifest_sha256 or sha256_file(temporary / "materialized_transition_slices.csv") != hashes["materialized_transition_slices"]:
            raise ValueError("Proposal or book changed while preparing acceptance.")
        temporary.rename(archive)
    finally:
        if temporary.exists():
            rmtree(temporary)
    _replace_positions(positions_path, archive / "positions_after.csv")
    return receipt
