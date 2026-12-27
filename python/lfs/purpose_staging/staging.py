"""Human-in-the-loop Purpose staging and common-pool reconciliation.

The production Purpose source remains untouched while the reviewer iterates.
The same dated workspace is updated in place; ``working_revision`` advances
with each successful turn and never resets the underlying staged state.
Each turn applies reviewer-selected Purpose lever values, records any capital
or SIP released by lower values, then allocates the resulting pool according
to explicit acquisition percentages. Acquisition amounts are applied to the
recipient Purpose's staged value/SIP. Achievability is then recalculated using
the observed upper return already persisted for that Purpose's FINAL winner.

The module is deliberately a review-stage tool, not an optimizer and not a
replacement for FUND -> TEAM -> COMPOSITION -> MISSION -> FINAL.
"""
from __future__ import annotations

from core.hashing import sha256_file

import csv
import json
import logging
import os
import shutil
from dataclasses import replace
from decimal import Decimal
from datetime import date, datetime
from pathlib import Path
from typing import Any

from lfs.layout import achievability_path, purpose_intent_path, lfs_manifest_path
from lfs.final.publication import has_formation_provenance, validate_final_review
from lfs.reviewed_capital import (
    SCHEMA_VERSION as REVIEWED_CAPITAL_VERSION, cents, final_summary_names,
    reviewed_capital_path, target_capital, working_money,
)
from lps.purpose_capital import complete_purpose_capital, exact_purpose_capital_from_positions
from lfs.mission.achievability import required_annual_return
from lfs.mission.achievability_interpretation import AchievabilityStatus
from lfs.mission.models import Purpose
from .purpose_staging_adapter import load_intent_rows

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data"
PURPOSES_PATH = purpose_intent_path(DATA_DIR)
SCHEMA_VERSION = 4
EPSILON = 1e-8
INTENT_FIELDS = ["name", "due", "desired", "monthly_plan"]
PURPOSE_FIELDS = ["name", "due", "value", "desired", "monthly_plan"]
TURN_FIELDS = [
    "purpose", "value", "monthly_plan",
    "capital_acquire_pct", "sip_acquire_pct",
]
LEDGER_FIELDS = ["turn", "kind", "purpose", "amount", "pool_after"]
RESULT_FIELDS = [
    "purpose", "value", "monthly_plan", "desired", "due", "horizon_years",
    "required_annual_return", "observed_upper_return", "status",
]


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        with tmp.open("w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def _csv_text(fields: list[str], rows: list[dict[str, Any]]) -> str:
    from io import StringIO
    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    _atomic_write(path, _csv_text(fields, rows))


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _number(value: str, field: str) -> float | None:
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    try:
        result = float(text)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc
    if not result == result or result in (float("inf"), float("-inf")):
        raise ValueError(f"Non-finite {field}: {value!r}")
    return result


def _parse_due(raw: str, name: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError:
        try:
            return datetime.strptime(raw, "%d-%b-%Y").date()
        except ValueError as exc:
            raise ValueError(f"Invalid Purpose due date for {name}: {raw!r}") from exc


def _floor_years(start: date, due: date) -> int:
    years = due.year - start.year
    try:
        anniversary = start.replace(year=start.year + years)
    except ValueError:
        anniversary = start.replace(year=start.year + years, day=28)
    if anniversary > due:
        years -= 1
    return years


def _load_staged_rows(path: Path) -> dict[str, dict[str, str]]:
    rows = _read_csv(path)
    if not rows or set(rows[0]) != set(PURPOSE_FIELDS):
        raise ValueError(f"Staged Purpose file has an unexpected column layout: {path}")
    result: dict[str, dict[str, str]] = {}
    for row in rows:
        name = row["name"].strip()
        if not name or name in result:
            raise ValueError(f"Blank or duplicate Purpose: {name!r}")
        value = _number(row["value"], "value")
        if value is None or value < 0:
            raise ValueError(f"Purpose value must be finite and non-negative: {name}")
        result[name] = {field: row.get(field, "") for field in PURPOSE_FIELDS}
    return result


def _purpose(row: dict[str, str], as_of: date) -> Purpose:
    value = _number(row["value"], "value")
    assert value is not None
    desired = _number(row.get("desired", ""), "desired")
    monthly = _number(row.get("monthly_plan", ""), "monthly_plan")
    if desired is not None and desired < 0:
        raise ValueError(f"Negative desired target: {row['name']}")
    if monthly is not None and monthly < 0:
        raise ValueError(f"Negative monthly plan: {row['name']}")
    due_raw = row.get("due", "").strip()
    if due_raw and due_raw.upper() != "NA":
        due = _parse_due(due_raw, row["name"])
        years = _floor_years(as_of, due)
        if years <= 0:
            raise ValueError(f"Purpose due date is not beyond as-of date: {row['name']}")
        return Purpose(
            name=row["name"],
            due=due,
            capital=value,
            desired_target=desired,
            monthly_contribution=monthly,
            horizon_years=years,
        )
    return Purpose(
        name=row["name"],
        capital=value,
        desired_target=None,
        monthly_contribution=None,
        horizon_years=None,
    )


def _directory(data_dir: Path, as_of: str) -> Path:
    return data_dir.parent / "output" / "purpose_staging" / as_of


def initialize_staging(as_of: str, *, data_dir: Path = DATA_DIR) -> Path:
    date.fromisoformat(as_of)
    source = purpose_intent_path(data_dir)
    positions_path = data_dir / "lps" / "positions.csv"
    # Production must consume a completed, whole-family FINAL publication.
    # Low-level synthetic/legacy fixture callers without provenance retain
    # compatibility; a present new-contract manifest is never ignored.
    publication_hash = None
    if data_dir == DATA_DIR or has_formation_provenance(data_dir):
        publication_hash = validate_final_review(data_dir=data_dir, as_of=as_of)
    rows = load_intent_rows(source, positions_path)
    directory = _directory(data_dir, as_of)
    directory.mkdir(parents=True, exist_ok=True)
    _write_csv(directory / "purposes_staged.csv", PURPOSE_FIELDS, list(rows.values()))
    _write_csv(directory / "reconciliation_ledger.csv", LEDGER_FIELDS, [])
    _write_csv(directory / "achievability_latest.csv", RESULT_FIELDS, [])
    state = {
        "schema_version": SCHEMA_VERSION,
        "as_of": as_of,
        "source_purposes_sha256": sha256_file(source),
        "positions_sha256": sha256_file(positions_path),
        "final_summary_sha256": sha256_file(data_dir / "lfs" / "purpose_summaries.csv") if (data_dir / "lfs" / "purpose_summaries.csv").is_file() else None,
        "final_publication_sha256": publication_hash,
        "turn": 0,
        "working_revision": 0,
        "working_capital": {name: format(working_money(row["value"]), "f") for name, row in rows.items()},
        "pool_capital": 0.0,
        "pool_monthly_sip": 0.0,
        "initial_capital": format(sum((working_money(row["value"]) for row in rows.values()), Decimal("0")), "f"),
        "initial_monthly_sip": format(_monthly_total(rows), "f"),
        "additional_capital": "0.00",
        "additional_monthly_sip": "0.00",
        "working_monthly_sip": _monthly_state(rows),
        "status": "STAGING",
    }
    _atomic_write(directory / "staging_state.json", json.dumps(state, indent=2, sort_keys=True) + "\n")
    _atomic_write(directory / "staging.log", f"START as_of={as_of} source={source}\n")
    return directory


def _state(directory: Path) -> dict[str, Any]:
    path = directory / "staging_state.json"
    if not path.is_file():
        raise FileNotFoundError(f"Staging state missing; initialize first: {path}")
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported Purpose Staging schema {state.get('schema_version')!r}; "
            f"expected {SCHEMA_VERSION}. Reinitialize the staging workspace."
        )
    return state


def _logger(path: Path) -> logging.Logger:
    logger = logging.getLogger(f"lakshya.family.staging.{path}")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


class _DeferredLogger:
    """Collect turn events until all prospective validation succeeds."""

    def __init__(self) -> None:
        self.messages: list[tuple[str, tuple[Any, ...]]] = []

    def info(self, message: str, *args: Any) -> None:
        self.messages.append((message, args))


def _flush_deferred_log(path: Path, deferred: _DeferredLogger, *, turn: int, turn_path: Path, pool_capital: float, pool_sip: float) -> None:
    logger = _logger(path)
    logger.info("TURN_START turn=%s input=%s", turn, turn_path)
    for message, args in deferred.messages:
        logger.info(message, *args)
    logger.info("TURN_COMPLETE turn=%s pool_capital=%.2f pool_monthly_sip=%.2f", turn, pool_capital, pool_sip)


def _acquisition_percentages(rows: list[dict[str, str]]) -> tuple[float, float]:
    capital = 0.0
    sip = 0.0
    for row in rows:
        for field in ("capital_acquire_pct", "sip_acquire_pct"):
            value = _number(row.get(field, ""), field)
            if value is None:
                continue
            if not 0.0 <= value <= 100.0:
                raise ValueError(f"{field} must be between 0 and 100: {row['purpose']}")
            if field == "capital_acquire_pct":
                capital += value
            else:
                sip += value
    if capital > 100.0 + EPSILON or sip > 100.0 + EPSILON:
        raise ValueError("Acquisition percentages cannot exceed 100%")
    return capital, sip


def _apply_levers(staged: dict[str, dict[str, str]], rows: list[dict[str, str]], turn: int, logger: Any) -> dict[str, dict[str, str]]:
    names = [row["purpose"].strip() for row in rows]
    if len(names) != len(set(names)):
        raise ValueError("Turn input contains duplicate Purposes")
    unknown = set(names) - set(staged)
    if unknown:
        raise ValueError(f"Turn references unknown Purposes: {sorted(unknown)}")
    updated = {name: dict(row) for name, row in staged.items()}
    for change in rows:
        name = change["purpose"].strip()
        current = updated[name]
        for field in ("value", "monthly_plan"):
            proposed = change.get(field, "").strip()
            if not proposed:
                continue
            if field in ("value", "monthly_plan"):
                number = _number(proposed, field)
                assert number is not None
                if number < 0:
                    raise ValueError(f"Negative {field} for {name}")
                current[field] = format(working_money(proposed), "f")
                logger.info("TURN=%s LEVER purpose=%s field=%s value=%s", turn, name, field, number)
            else:
                current[field] = proposed
                logger.info("TURN=%s LEVER purpose=%s field=%s value=%s", turn, name, field, proposed)
    return updated


def _release_deltas(before: dict[str, dict[str, str]], after: dict[str, dict[str, str]], turn: int, logger: Any, pool_capital: float, pool_sip: float, ledger: list[dict[str, Any]]) -> tuple[float, float]:
    for name in sorted(before):
        old_value = working_money(before[name]["value"])
        new_value = working_money(after[name]["value"])
        delta = old_value - new_value
        if delta > 0:
            pool_capital = float(working_money(pool_capital) + delta)
            ledger.append({"turn": turn, "kind": "RELEASE_CAPITAL", "purpose": name, "amount": f"{delta:.2f}", "pool_after": f"{pool_capital:.2f}"})
            logger.info("TURN=%s RELEASE_CAPITAL purpose=%s amount=%.2f pool=%.2f", turn, name, delta, pool_capital)
        elif delta < 0:
            raise ValueError(f"Purpose {name} increased value by {-delta:.2f}; fund increases through pool percentages, not silent money creation")
        old_sip = working_money(before[name]["monthly_plan"].strip() or "0")
        new_sip = working_money(after[name]["monthly_plan"].strip() or "0")
        delta_sip = old_sip - new_sip
        if delta_sip > 0:
            pool_sip = float(working_money(pool_sip) + delta_sip)
            ledger.append({"turn": turn, "kind": "RELEASE_SIP", "purpose": name, "amount": f"{delta_sip:.2f}", "pool_after": f"{pool_sip:.2f}"})
            logger.info("TURN=%s RELEASE_SIP purpose=%s amount=%.2f pool=%.2f", turn, name, delta_sip, pool_sip)
        elif delta_sip < 0:
            raise ValueError(f"Purpose {name} increased monthly_plan by {-delta_sip:.2f}; fund increases through pool percentages, not silent SIP creation")
    return pool_capital, pool_sip


def _apply_acquisitions(staged: dict[str, dict[str, str]], rows: list[dict[str, str]], turn: int, pool_capital: float, pool_sip: float, ledger: list[dict[str, Any]], logger: Any) -> tuple[float, float]:
    capital_pct, sip_pct = _acquisition_percentages(rows)
    base_capital = working_money(pool_capital)
    base_sip = working_money(pool_sip)
    acquired_capital = Decimal("0")
    cumulative_capital_pct = Decimal("0")
    acquired_sip = Decimal("0")
    cumulative_sip_pct = Decimal("0")
    for row in rows:
        name = row["purpose"].strip()
        cp = Decimal((row.get("capital_acquire_pct") or "").strip() or "0")
        if cp:
            cumulative_capital_pct += cp
            if cumulative_capital_pct > 100:
                raise ValueError("Capital acquisition percentages cannot exceed 100%")
            # Round the cumulative share, not each independent share. A full
            # allocation consumes the pool exactly, including the last cent.
            amount = cents(base_capital * cumulative_capital_pct / 100) - acquired_capital
            acquired_capital += amount
            staged[name]["value"] = format(working_money(staged[name]["value"]) + amount, "f")
            ledger.append({"turn": turn, "kind": "ACQUIRE_CAPITAL", "purpose": name, "amount": f"{amount:.2f}", "pool_after": f"{base_capital - acquired_capital:.2f}"})
            logger.info("TURN=%s ACQUIRE_CAPITAL purpose=%s pct=%.4f amount=%.2f pool=%.2f", turn, name, cp, amount, base_capital - acquired_capital)
        sp = Decimal((row.get("sip_acquire_pct") or "").strip() or "0")
        if sp:
            cumulative_sip_pct += sp
            if cumulative_sip_pct > 100:
                raise ValueError("SIP acquisition percentages cannot exceed 100%")
            amount = cents(base_sip * cumulative_sip_pct / 100) - acquired_sip
            acquired_sip += amount
            staged[name]["monthly_plan"] = format(working_money(staged[name]["monthly_plan"].strip() or "0") + amount, "f")
            ledger.append({"turn": turn, "kind": "ACQUIRE_SIP", "purpose": name, "amount": f"{amount:.2f}", "pool_after": f"{base_sip - acquired_sip:.2f}"})
            logger.info("TURN=%s ACQUIRE_SIP purpose=%s pct=%.4f amount=%.2f pool=%.2f", turn, name, sp, amount, base_sip - acquired_sip)
    pool_capital = float(base_capital - acquired_capital)
    pool_sip = float(base_sip - acquired_sip)
    return pool_capital, pool_sip


def _summary_rows(review_dir: Path) -> list[dict[str, str]]:
    """Return one FINAL summary row per Purpose.

    Production archives every Purpose into ``purpose_summaries.csv``. A review
    fixture may still keep one single-row ``{purpose}_summary.csv`` per Purpose.
    """
    consolidated = review_dir / "purpose_summaries.csv"
    if consolidated.is_file():
        return _read_csv(consolidated)
    rows: list[dict[str, str]] = []
    for summary in sorted(review_dir.glob("*_summary.csv")):
        file_rows = _read_csv(summary)
        if len(file_rows) != 1:
            continue
        rows.extend(file_rows)
    return rows


def _observed_upper_returns(data_dir: Path, as_of: str, required_purposes: set[str] | None = None) -> dict[str, float]:
    review_dir = data_dir / "lfs"
    output_dir = data_dir.parent / "output"
    result: dict[str, float] = {}
    for row in _summary_rows(review_dir):
        purpose = row.get("purpose", "")
        winner = row.get("primary_winner", "")
        if not purpose or not winner:
            continue
        if required_purposes is not None and purpose not in required_purposes:
            continue
        checkpoint = achievability_path(output_dir, purpose)
        if not checkpoint.is_file():
            raise FileNotFoundError(f"Achievability checkpoint missing: {checkpoint}")
        matches = [row for row in _read_csv(checkpoint) if row.get("composition") == winner]
        if len(matches) != 1 or not matches[0].get("observed_upper_return"):
            raise ValueError(f"Cannot recover observed upper return for {purpose}")
        result[purpose] = float(matches[0]["observed_upper_return"])
    return result


def _validate_review_sources(data_dir: Path, state: dict, as_of: str) -> None:
    if state.get("as_of") != as_of:
        raise ValueError("Staging as-of mismatch.")
    for key, path in (
        ("source_purposes_sha256", purpose_intent_path(data_dir)),
        ("positions_sha256", data_dir / "lps" / "positions.csv"),
    ):
        if state.get(key) != sha256_file(path):
            raise ValueError(f"Staging source changed: {key}; reinitialize review.")
    if state.get("final_publication_sha256") is not None or data_dir == DATA_DIR or has_formation_provenance(data_dir):
        if validate_final_review(data_dir=data_dir, as_of=as_of) != state.get("final_publication_sha256"):
            raise ValueError("FINAL publication changed; reinitialize review.")
    summary = data_dir / "lfs" / "purpose_summaries.csv"
    actual = sha256_file(summary) if summary.is_file() else None
    if actual != state.get("final_summary_sha256"):
        raise ValueError("FINAL summary changed; reinitialize review.")


def _monthly_state(rows: dict[str, dict[str, str]]) -> dict[str, str]:
    return {name: format(working_money(row["monthly_plan"].strip() or "0"), "f") for name, row in rows.items()}


def _monthly_total(rows: dict[str, dict[str, str]]) -> Decimal:
    return sum((Decimal(value) for value in _monthly_state(rows).values()), Decimal("0"))


def _validate_budgets(state: dict, rows: dict[str, dict[str, str]]) -> None:
    capital = sum((working_money(row["value"]) for row in rows.values()), Decimal("0"))
    if capital + working_money(state["pool_capital"]) != working_money(state["initial_capital"]) + working_money(state["additional_capital"]):
        raise ValueError("Capital budget is not conserved.")
    if _monthly_total(rows) + working_money(state["pool_monthly_sip"]) != working_money(state["initial_monthly_sip"]) + working_money(state["additional_monthly_sip"]):
        raise ValueError("Monthly SIP budget is not conserved.")


def _revise_funding(pool: float, previous: object, proposed: object | None, *,
                    label: str, turn: int, ledger: list[dict[str, Any]], logger: Any) -> tuple[float, Decimal]:
    """Revise a cumulative extra commitment, never a factual holding."""
    old = working_money(previous)
    new = old if proposed is None else working_money(proposed)
    change = new - old
    balance = working_money(pool) + change
    if balance < 0:
        raise ValueError(f"Cannot reduce additional {label} funding below the allocated amount; release resources first.")
    if change:
        kind = ("ADD_" if change > 0 else "WITHDRAW_") + label
        ledger.append({"turn": turn, "kind": kind, "purpose": "", "amount": format(abs(change), "f"), "pool_after": format(balance, "f")})
        logger.info("TURN=%s %s amount=%s pool=%s", turn, kind, abs(change), balance)
    return float(balance), new


def _validate_working_capital(state: dict, rows: dict[str, dict[str, str]]) -> None:
    actual = {name: format(working_money(row["value"]), "f") for name, row in rows.items()}
    if state.get("working_capital") != actual:
        raise ValueError("Staged capital differs from the completed working revision.")
    if state.get("working_monthly_sip") != _monthly_state(rows):
        raise ValueError("Staged monthly SIP differs from the completed working revision.")
    _validate_budgets(state, rows)


def run_turn(as_of: str, turn_path: Path, *, data_dir: Path = DATA_DIR,
             additional_capital: str | Decimal | None = None,
             additional_monthly_sip: str | Decimal | None = None) -> Path:
    as_of_date = date.fromisoformat(as_of)
    directory = _directory(data_dir, as_of)
    state = _state(directory)
    if state.get("status") != "STAGING":
        raise ValueError("Staging workspace is already committed")
    _validate_review_sources(data_dir, state, as_of)
    rows = _read_csv(turn_path)
    if not rows or set(rows[0]) != set(TURN_FIELDS):
        raise ValueError(f"Turn input has an unexpected column layout: {turn_path}")
    staged_path = directory / "purposes_staged.csv"
    before = _load_staged_rows(staged_path)
    _validate_working_capital(state, before)
    turn = int(state["turn"]) + 1
    deferred = _DeferredLogger()
    after = _apply_levers(before, rows, turn, deferred)
    ledger = _read_csv(directory / "reconciliation_ledger.csv")
    # Releases and changes in new funding establish the common pools available for this turn.
    pool_capital, pool_sip = _release_deltas(before, after, turn, deferred, float(state["pool_capital"]), float(state["pool_monthly_sip"]), ledger)
    pool_capital, extra_capital = _revise_funding(pool_capital, state["additional_capital"], additional_capital, label="CAPITAL", turn=turn, ledger=ledger, logger=deferred)
    pool_sip, extra_sip = _revise_funding(pool_sip, state["additional_monthly_sip"], additional_monthly_sip, label="SIP", turn=turn, ledger=ledger, logger=deferred)
    pool_capital, pool_sip = _apply_acquisitions(after, rows, turn, pool_capital, pool_sip, ledger, deferred)
    next_budget = dict(state, pool_capital=pool_capital, pool_monthly_sip=pool_sip,
                       additional_capital=format(extra_capital, "f"), additional_monthly_sip=format(extra_sip, "f"))
    _validate_budgets(next_budget, after)

    purposes = {name: _purpose(row, as_of_date) for name, row in after.items()}
    required_by_purpose = {name: required_annual_return(purpose, allow_unfunded=True)
                           for name, purpose in purposes.items()}
    required_purposes = {name for name, purpose in purposes.items() if purpose.has_achievability}
    # Reassess the funding requirement against frozen FINAL evidence without choosing a new Composition.
    observed = _observed_upper_returns(data_dir, as_of, required_purposes=required_purposes)
    evidence_hashes = {name: sha256_file(achievability_path(data_dir.parent / "output", name)) for name in required_purposes if name in observed}
    results: list[dict[str, Any]] = []
    for name, row in after.items():
        purpose = purposes[name]
        required = required_by_purpose[name]
        upper = observed.get(name)
        if purpose.is_unfunded:
            status = AchievabilityStatus.UNFUNDED.value
        elif required is None:
            status = AchievabilityStatus.NOT_APPLICABLE.value
        elif upper is None:
            status = AchievabilityStatus.INSUFFICIENT_EVIDENCE.value
        else:
            status = (AchievabilityStatus.WITHIN_OBSERVED_TERRAIN.value if required <= upper else AchievabilityStatus.BEYOND_OBSERVED_TERRAIN.value)
        results.append({
            "purpose": name,
            "value": f"{(_number(row['value'], 'value') or 0.0):.2f}",
            "monthly_plan": "" if not row["monthly_plan"].strip() else f"{(_number(row['monthly_plan'], 'monthly_plan') or 0.0):.2f}",
            "desired": "" if not row["desired"].strip() else f"{(_number(row['desired'], 'desired') or 0.0):.2f}",
            "due": row["due"],
            "horizon_years": purpose.horizon_years or purpose.analytical_horizon_years or "",
            "required_annual_return": "" if required is None else f"{required:.10f}",
            "observed_upper_return": "" if upper is None else f"{upper:.10f}",
            "status": status,
        })

    # Complete budget and evidence checks before replacing the working revision.
    _write_csv(staged_path, PURPOSE_FIELDS, list(after.values()))
    _write_csv(directory / "reconciliation_ledger.csv", LEDGER_FIELDS, ledger)
    _write_csv(directory / "achievability_latest.csv", RESULT_FIELDS, results)
    state.update(next_budget)
    state.update({"working_monthly_sip": _monthly_state(after), "working_capital": {name: format(working_money(row["value"]), "f") for name, row in after.items()}, "achievability_sha256": evidence_hashes, "turn": turn, "working_revision": turn, "pool_capital": pool_capital, "pool_monthly_sip": pool_sip, "last_turn_input_sha256": sha256_file(turn_path)})
    _atomic_write(directory / "staging_state.json", json.dumps(state, indent=2, sort_keys=True) + "\n")
    _flush_deferred_log(directory / "staging.log", deferred, turn=turn, turn_path=turn_path, pool_capital=pool_capital, pool_sip=pool_sip)
    return directory


def commit_staging(as_of: str, *, data_dir: Path = DATA_DIR) -> Path:
    date.fromisoformat(as_of)
    directory = _directory(data_dir, as_of)
    state = _state(directory)
    if state.get("status") != "STAGING":
        raise ValueError("Staging workspace is not committable")
    if abs(float(state["pool_capital"])) > EPSILON or abs(float(state["pool_monthly_sip"])) > EPSILON:
        raise ValueError("Cannot commit while common-pool balances remain")
    _validate_review_sources(data_dir, state, as_of)
    authoritative = purpose_intent_path(data_dir)
    staged = directory / "purposes_staged.csv"
    backup = directory / "purposes_before_commit.csv"
    staged_rows = _load_staged_rows(staged)
    _validate_working_capital(state, staged_rows)
    positions_path = data_dir / "lps" / "positions.csv"
    summary_path = data_dir / "lfs" / "purpose_summaries.csv"
    if final_summary_names(summary_path, as_of) != set(staged_rows):
        raise ValueError("Staged and FINAL Purpose coverage differs.")
    for name, expected in state.get("achievability_sha256", {}).items():
        if sha256_file(achievability_path(data_dir.parent / "output", name)) != expected:
            raise ValueError(f"Achievability evidence changed for {name}; repeat review.")
    current = complete_purpose_capital(exact_purpose_capital_from_positions(positions_path), staged_rows)
    reviewed = {name: working_money(row["value"]) for name, row in staged_rows.items()}
    target = target_capital(current, reviewed, additional_capital=working_money(state["additional_capital"]))
    # A zero-turn commit can approve CURRENT, but cannot authorize redistribution.
    if state["working_revision"] == 0 and target != current:
        raise ValueError("Capital redistribution requires a completed review turn.")
    for name, row in staged_rows.items():
        purpose = replace(_purpose(row, date.fromisoformat(as_of)), capital=float(target[name]))
        if purpose.is_unfunded:
            raise ValueError(f"Purpose {name} has a positive target but no capital or monthly funding; assign funding before commit.")
    # Use validated source intent and exact TARGET, not editable presentation files.
    from .review_surface import APPROVED_REVIEW_FILENAME, approved_review_csv
    report = data_dir / "lfs" / APPROVED_REVIEW_FILENAME
    report_text = approved_review_csv(
        as_of, data_dir=data_dir, before=load_intent_rows(authoritative, positions_path),
        staged=staged_rows, current=current, target=target,
        allow_missing=not state.get("final_publication_sha256"),
    )
    publication = reviewed_capital_path(data_dir / "lfs")
    payload = {
        # Normalized synthetic/legacy reviews have no Formation publication.
        "schema_version": REVIEWED_CAPITAL_VERSION if state.get("final_publication_sha256") else 2,
        "status": "PREPARING",
        "as_of": as_of,
        "working_revision": state["working_revision"],
        "additional_capital": state["additional_capital"],
        "initial_monthly_sip": state["initial_monthly_sip"],
        "additional_monthly_sip": state["additional_monthly_sip"],
        "positions_sha256": state["positions_sha256"],
        "final_summary_sha256": sha256_file(summary_path),
        "staged_sha256": sha256_file(staged),
        "achievability_sha256": state.get("achievability_sha256", {}),
        "reviewed_capital": {name: format(value, "f") for name, value in reviewed.items()},
        "target_capital": {name: format(value, "f") for name, value in target.items()},
    }
    if state.get("final_publication_sha256"):
        manifest = json.loads(lfs_manifest_path(data_dir).read_text())
        payload["formation_evidence"] = {
            "analytical_inputs": manifest["analytical_inputs"],
            "lps_source_hashes": manifest["purpose_inputs"]["source_hashes"],
        }
    intent_rows = [
        {
            "name": row["name"],
            "due": row["due"],
            "desired": row["desired"],
            "monthly_plan": row["monthly_plan"],
        }
        for row in staged_rows.values()
    ]
    shutil.copy2(authoritative, backup)
    # Invalidate any previous publication before changing the intent file.
    # An interrupted multi-file commit is visible and cannot be consumed.
    _atomic_write(publication, json.dumps(payload, indent=2, sort_keys=True) + "\n")
    _atomic_write(report, report_text)
    _write_csv(authoritative, INTENT_FIELDS, intent_rows)
    state["status"] = "COMMITTED"
    state["committed_working_revision"] = state["working_revision"]
    state["committed_source_sha256"] = sha256_file(authoritative)
    _atomic_write(directory / "staging_state.json", json.dumps(state, indent=2, sort_keys=True) + "\n")
    payload.update(status="COMMITTED", purpose_intent_sha256=state["committed_source_sha256"],
                   approved_purpose_review_sha256=sha256_file(report))
    _atomic_write(publication, json.dumps(payload, indent=2, sort_keys=True) + "\n")
    with (directory / "staging.log").open("a", encoding="utf-8") as handle:
        handle.write(f"COMMIT as_of={as_of} source={authoritative}\n")
    return authoritative
