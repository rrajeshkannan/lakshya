"""Human attribution of observed physical balances, never transaction creation.

Only changed shared holdings need an allocation at CAS import. Later, an
explicit reviewed allocation can resolve any remaining observed holding.
Review tokens bind prior slices and complete unit-bearing source evidence;
NAV repricing does not invalidate a review. All amounts are units, not money.
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from .positions import Position, PositionId
from .reconciliation import _decimal_text, _evidence

FIELDS = ("investor", "folio", "isin", "slice", "units", "purpose", "observation_sha256")


def key(value):
    identity = value.id if isinstance(value, Position) else value
    return identity.investor, identity.folio, identity.isin


def purpose_names(path):
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    names = [row["name"].strip() for row in rows]
    if not names or any(not n for n in names) or len(set(names)) != len(names):
        raise ValueError("Invalid declared Purpose names.")
    return set(names)


def observation_digest(holding, prior, transactions):
    material = {
        "contract": 1,
        "holding": list(holding),
        "prior": sorted((p.id.slice, _decimal_text(p.units), p.purpose or "")
                        for p in prior if key(p) == holding),
        "unit_events": sorted(json.dumps(_evidence(t), sort_keys=True, separators=(",", ":"))
                              for t in transactions if key(t) == holding and t.units),
    }
    return sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def review_rows(holding, prior, transactions):
    """Show prior allocation and required observed total; human edits units."""
    digest = observation_digest(holding, prior, transactions)
    group = sorted((p for p in prior if key(p) == holding), key=lambda p: p.id.slice)
    total = sum((t.units for t in transactions if key(t) == holding and t.units), Decimal(0))
    rows = [{**dict(zip(FIELDS[:3], holding)), "slice": p.id.slice,
             "units": _decimal_text(p.units), "purpose": p.purpose or "",
             "observation_sha256": digest} for p in group]
    if not rows:
        rows = [{**dict(zip(FIELDS[:3], holding)), "slice": "slice-1",
                 "units": _decimal_text(total), "purpose": "", "observation_sha256": digest}]
    return rows, total


def read_allocations(path):
    grouped = defaultdict(list)
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("Attribution review has unexpected columns.")
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("Malformed attribution row.")
            if not any(v.strip() for v in row.values()):
                continue
            row = {k: v.strip() for k, v in row.items()}
            grouped[tuple(row[k] for k in FIELDS[:3])].append(row)
    return dict(grouped)


def accepted_allocation(holding, rows, prior, transactions, purposes, *, nav=None):
    """Full replacement of one holding's virtual slices at observed units."""
    expected = observation_digest(holding, prior, transactions)
    total = sum((t.units for t in transactions if key(t) == holding and t.units), Decimal(0))
    if total <= 0:
        raise ValueError("Attribution requires positive observed holding units.")
    result, slices, names = [], set(), set()
    for row in rows:
        if row["observation_sha256"] != expected:
            raise ValueError("Attribution review is stale; regenerate against current evidence.")
        units = Decimal(row["units"])
        name, slice_name = row["purpose"], row["slice"]
        if (not units.is_finite() or units <= 0 or name not in purposes
                or name in names or slice_name in slices or not slice_name.startswith("slice-")
                or not slice_name[6:].isdigit() or int(slice_name[6:]) < 1
                or str(int(slice_name[6:])) != slice_name[6:]):
            raise ValueError("Attribution requires positive units, declared unique Purposes and unique canonical Slices.")
        names.add(name)
        slices.add(slice_name)
        result.append(Position(PositionId(*holding, slice_name), units, nav,
                               units * nav if nav is not None else None, name))
    if sum((p.units for p in result), Decimal(0)) != total:
        raise ValueError(f"Attribution must conserve observed holding units exactly ({total}).")
    return sorted(result, key=lambda p: p.id.key)


def write_review(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise ValueError(f"Review file already exists; preserve or move it before generating: {path}")
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
