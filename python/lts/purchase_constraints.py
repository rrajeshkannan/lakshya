"""Check operator-supplied scheme purchase minima without changing the plan."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from .additional_investment import AdditionalInvestment
from .allocation_cascade import (TransitionSlice, materialize_transition_slices,
                                 materialized_transition_rows)
from .execution_playbook import ExecutionPlaybookRow, build_execution_playbook
from .models import TransitionDisposition

FIELDS = ("isin", "minimum_lumpsum", "minimum_sip", "minimum_additional")
KINDS = ("LUMPSUM", "SIP", "ADDITIONAL")
ZERO = Decimal(0)
CENT = Decimal("0.01")


def _minimum(value: str) -> Decimal:
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount <= ZERO or amount != amount.quantize(CENT):
            raise ValueError("Purchase minima must be positive rupee amounts with at most two decimals.")
    except InvalidOperation as exc:
        raise ValueError("Invalid purchase minimum; review purchase_constraints.csv.") from exc
    return amount


@dataclass(frozen=True)
class PurchaseRule:
    minimum_lumpsum: Decimal
    minimum_sip: Decimal
    minimum_additional: Decimal

    def minimum(self, kind: str) -> Decimal:
        return {"LUMPSUM": self.minimum_lumpsum, "SIP": self.minimum_sip,
                "ADDITIONAL": self.minimum_additional}[kind]


def load_purchase_rules(path: Path) -> dict[str, PurchaseRule]:
    """One complete row per ISIN; missing coverage is never a default."""
    if not path.is_file():
        return {}
    rules = {}
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("Purchase constraints have an unexpected column layout; use the annual runbook header.")
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("Malformed purchase constraint row.")
            row = {k: v.strip() for k, v in row.items()}
            if not any(row.values()):
                continue
            isin = row["isin"]
            if not isin or isin in rules:
                raise ValueError("Blank or duplicate ISIN in purchase constraints.")
            rules[isin] = PurchaseRule(*(_minimum(row[field]) for field in FIELDS[1:]))
    return rules


def assess_amount(rules: Mapping[str, PurchaseRule], *, isin: str,
                  kind: str, amount: Decimal) -> dict:
    """Compare a prospective amount with the applicable minimum, not execution eligibility."""
    amount = Decimal(amount)
    if not amount.is_finite() or amount < ZERO or kind not in KINDS:
        raise ValueError("Invalid prospective purchase amount or kind.")
    rule = rules.get(isin)
    minimum = rule.minimum(kind) if rule else None
    status = ("NO_PURCHASE" if not amount else "UNKNOWN_RULE" if minimum is None
              else "BELOW_MINIMUM" if amount < minimum else "COMPLIANT")
    return {"isin": isin, "kind": kind, "amount": format(amount, "f"), "status": status,
            "minimum": None if minimum is None else format(minimum, "f"),
            "shortfall": format(minimum - amount, "f") if status == "BELOW_MINIMUM" else None}


def purchase_preflight(*, rules, as_of: date, slices: Sequence[TransitionSlice],
                       additional: Sequence[AdditionalInvestment],
                       monthly: Sequence[AdditionalInvestment],
                       existing_positions=(),
                       playbook: Sequence[ExecutionPlaybookRow] | None = None,
                       selected_isins: Iterable[str] = ()) -> dict:
    """Check all purchase paths with no change to economic funding.

    An existing folio with retained units is additional; for a new/empty/
    fully redeemed destination check both lump sum and additional minima, since
    the timing of reinvestments, lump sums and SIP is not determined here.
    Monthly SIP is the installment rule, not a registration approval.
    """
    retained = {(s.current_investor, s.current_folio, s.current_isin)
                for s in slices if s.disposition == TransitionDisposition.RETAIN and s.units > ZERO}
    # An observed destination not in the cascade's active set can be a
    # zero-unit folio, not proof of eligibility for additional purchase.
    active = {(p.id.investor, p.id.folio, p.id.isin) for p in existing_positions if p.units > ZERO}
    checks = []

    def add(path, identity, purpose, slice_name, amount, reference):
        if amount <= ZERO:
            return
        investor, folio, isin = identity
        kinds = ("SIP",) if path == "MONTHLY_SIP" else (
            ("ADDITIONAL",) if identity in retained and identity in active
            else ("LUMPSUM", "ADDITIONAL"))
        for kind in kinds:
            row = assess_amount(rules, isin=isin, kind=kind, amount=amount)
            checks.append({"path": path, "reference": reference, "investor": investor,
                           "folio": folio, "purpose": purpose, "slice": slice_name,
                           "conditional_kind": len(kinds) > 1,
                           "amount_basis": "PLANNING_ESTIMATE" if path == "REINVESTMENT" else "PLANNED_AMOUNT",
                           "execution_recheck_required": True, **row})

    # The playbook owns the canonical grouping and order sequence. Estimate
    # source redemption value using the rounded execution units and source NAV;
    # never treat this as actual net proceeds or target allotment.
    if playbook is None:
        playbook = build_execution_playbook(materialized_transition_rows(materialize_transition_slices(slices)))
    source_nav = {(s.current_investor,s.current_folio,s.current_isin): s.nav for s in slices}
    for index, order in enumerate(playbook, start=1):
        amount = order.units_to_redeem * source_nav[(order.source_investor,order.source_folio,order.source_isin)]
        add("REINVESTMENT", (order.target_investor,order.target_folio,order.target_isin),
            order.purpose, order.target_slice, amount, f"ORD-{index:03d}")
    for path, rows in (("ADDITIONAL_CAPITAL", additional), ("MONTHLY_SIP", monthly)):
        for index, row in enumerate(rows, start=1):
            add(path, (row.investor,row.folio,row.isin),row.purpose,row.slice,row.amount,str(index))
    # Check coverage even for FINAL funds which need no purchases this year.
    missing_isins = sorted(set(selected_isins) - rules.keys())
    amount_issues = sum(row["status"] != "COMPLIANT" for row in checks)
    return {"contract_version": 2, "as_of": as_of.isoformat(),
            "status": "REVIEW_REQUIRED" if amount_issues or missing_isins else (
                "CHECKED_MINIMUMS" if checks else "NO_PURCHASES"),
            "missing_isins": missing_isins,
            "check_count": len(checks), "issue_count": amount_issues,
            "amounts_modified": False, "execution_recheck_required": bool(checks),
            "checks": checks}
