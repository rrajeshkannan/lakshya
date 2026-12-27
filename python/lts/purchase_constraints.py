"""Dated scheme purchase rules; validate economic proposals without changing them.

A minimum and an increment are not universal fund properties. The explicit
rule is for an ISIN, transaction kind and operator-selected execution
channel. Values come from reviewed scheme/platform evidence, not NAV data.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
from pathlib import Path
from typing import Mapping, Sequence

from .additional_investment import AdditionalInvestment
from .allocation_cascade import (TransitionSlice, materialize_transition_slices,
                                 materialized_transition_rows)
from .execution_playbook import ExecutionPlaybookRow, build_execution_playbook
from .models import TransitionDisposition

FIELDS = ("isin", "kind", "minimum", "increment", "increment_basis",
          "verified_on", "valid_until", "source")
KINDS = ("INITIAL", "ADDITIONAL", "MONTHLY_SIP")
ZERO = Decimal(0)
CENT = Decimal("0.01")


def money(value) -> Decimal:
    amount = Decimal(value)
    if not amount.is_finite() or amount < ZERO or amount != amount.quantize(CENT):
        raise ValueError("Purchase rule amounts must be finite nonnegative paise amounts.")
    return amount


@dataclass(frozen=True)
class PurchaseRule:
    isin: str
    kind: str
    minimum: Decimal
    increment: Decimal
    increment_basis: str
    verified_on: date
    valid_until: date | None
    source: str

    @property
    def first(self) -> Decimal:
        if self.increment_basis == "MINIMUM":
            return self.minimum
        return (self.minimum / self.increment).to_integral_value(rounding=ROUND_CEILING) * self.increment

    def current_at(self, as_of: date) -> bool:
        return self.verified_on <= as_of and (self.valid_until is None or as_of <= self.valid_until)


def load_purchase_rules(path: Path) -> dict[tuple[str, str], PurchaseRule]:
    """Header-only or absent input is unknown coverage, never universal defaults."""
    if not path.is_file():
        return {}
    rules = {}
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("Purchase constraints have an unexpected column layout.")
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("Malformed purchase constraint row.")
            row = {k: v.strip() for k, v in row.items()}
            if not any(row.values()):
                continue
            isin, kind, basis = row["isin"], row["kind"], row["increment_basis"]
            minimum, increment = money(row["minimum"]), money(row["increment"])
            verified = date.fromisoformat(row["verified_on"])
            until = date.fromisoformat(row["valid_until"]) if row["valid_until"] else None
            key = (isin, kind)
            if (not isin or kind not in KINDS or basis not in ("ZERO", "MINIMUM")
                    or minimum <= ZERO or increment <= ZERO or not row["source"]
                    or (until is not None and until < verified) or key in rules):
                raise ValueError("Invalid or duplicate purchase constraint; review dated source.")
            rules[key] = PurchaseRule(isin, kind, minimum, increment, basis, verified, until, row["source"])
    return rules


def _text(value):
    return None if value is None else format(value, "f")


def assess_amount(rules: Mapping[tuple[str, str], PurchaseRule], *, isin: str,
                  kind: str, amount: Decimal, as_of: date) -> dict:
    """Return an exact amount check and advisory alternatives, never spend money.

    For a future reinvestment estimate, amount can be sub-paise; the same
    check identifies allowable paise alternatives. Zero means no instruction.
    """
    amount = Decimal(amount)
    if not amount.is_finite() or amount < ZERO or kind not in KINDS:
        raise ValueError("Invalid prospective purchase amount or kind.")
    result = {"isin": isin, "kind": kind, "as_of": as_of.isoformat(),
              "amount": _text(amount), "status": "NO_PURCHASE" if not amount else "UNKNOWN_RULE",
              "minimum": None, "increment": None, "increment_basis": None,
              "verified_on": None, "valid_until": None, "source": None,
              "permitted_at_or_below": None, "permitted_at_or_above": None,
              "residual_if_rounded_down": None, "extra_if_rounded_up": None}
    if not amount:
        return result
    rule = rules.get((isin, kind))
    if rule is None:
        return result
    result.update(minimum=_text(rule.minimum), increment=_text(rule.increment),
                  increment_basis=rule.increment_basis, verified_on=rule.verified_on.isoformat(),
                  valid_until=rule.valid_until.isoformat() if rule.valid_until else None,
                  source=rule.source)
    if not rule.current_at(as_of):
        result["status"] = "RULE_DATE_REVIEW"
        return result
    first = rule.first
    if amount < first:
        lower, upper = ZERO, first
        status = "BELOW_MINIMUM" if amount < rule.minimum else "INVALID_MULTIPLE"
    else:
        offset = (amount-first)/rule.increment
        lower = first + offset.to_integral_value(rounding=ROUND_FLOOR)*rule.increment
        upper = first + offset.to_integral_value(rounding=ROUND_CEILING)*rule.increment
        status = "COMPLIANT" if lower == amount else "INVALID_MULTIPLE"
    result.update(status=status, permitted_at_or_below=_text(lower),
                  permitted_at_or_above=_text(upper),
                  residual_if_rounded_down=_text(amount-lower),
                  extra_if_rounded_up=_text(upper-amount))
    return result


def purchase_preflight(*, rules, as_of: date, slices: Sequence[TransitionSlice],
                       additional: Sequence[AdditionalInvestment],
                       monthly: Sequence[AdditionalInvestment],
                       existing_positions=(),
                       playbook: Sequence[ExecutionPlaybookRow] | None = None) -> dict:
    """Check all purchase paths with no change to economic funding.

    An existing folio with retained units is additional; for a new/empty/
    fully redeemed destination check both initial and later purchases, since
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
        kinds = ("MONTHLY_SIP",) if path == "MONTHLY_SIP" else (
            ("ADDITIONAL",) if identity in retained and identity in active
            else ("INITIAL", "ADDITIONAL"))
        for kind in kinds:
            row = assess_amount(rules, isin=isin, kind=kind, amount=amount, as_of=as_of)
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
    issues = sum(row["status"] != "COMPLIANT" for row in checks)
    return {"contract_version": 1, "as_of": as_of.isoformat(),
            "status": "REVIEW_REQUIRED" if issues else ("CHECKED_AT_PLAN_DATE" if checks else "NO_PURCHASES"),
            "check_count": len(checks), "issue_count": issues,
            "amounts_modified": False, "execution_recheck_required": bool(checks),
            "checks": checks}
