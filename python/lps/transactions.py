"""First-class factual Transaction model owned by LPS."""

from __future__ import annotations

import json
from hashlib import sha256
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Transaction:
    """Normalized transaction retained by LPS as source-derived evidence."""

    transaction_date: date
    event_type: str
    investor: str
    folio: str
    isin: str
    units: Decimal | None
    amount: Decimal | None
    price: Decimal | None
    source_description: str


def decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    if not value.is_finite():
        raise ValueError("Non-finite Transaction evidence.")
    raw = format(value, "f")
    return raw.rstrip("0").rstrip(".") if "." in raw and value else (raw if value else "0")


def transaction_evidence(transaction: Transaction) -> dict:
    return {
        "date": transaction.transaction_date.isoformat(),
        "event_type": transaction.event_type,
        "investor": transaction.investor,
        "folio": transaction.folio,
        "isin": transaction.isin,
        "units": decimal_text(transaction.units),
        "amount": decimal_text(transaction.amount),
        "price": decimal_text(transaction.price),
        "description": transaction.source_description,
    }


def transaction_evidence_id(evidence: dict) -> str:
    return sha256(json.dumps(evidence, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode()).hexdigest()


__all__ = ["Transaction", "decimal_text", "transaction_evidence", "transaction_evidence_id"]
