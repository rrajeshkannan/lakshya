"""Hard validation checks for the CAS import boundary."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable, Mapping

from .models import ReconciliationResult


def reconcile_unit_balance(
    opening_units: Decimal,
    printed_closing_units: Decimal,
    transactions: Iterable[Any],
) -> ReconciliationResult:
    """Reconstruct closing units using casparser's signed unit movements.

    casparser normalizes transaction ``units`` to economic movement signs
    before returning the CASData object. In particular, redemption and
    switch-out units are negative. Lakshya must preserve those source
    semantics rather than applying a second sign based on transaction type.
    """
    computed = Decimal(opening_units)
    for transaction in transactions:
        units = getattr(transaction, "units", None)
        if units is None:
            continue
        computed += Decimal(str(units))

    return ReconciliationResult(
        opening_units=Decimal(opening_units),
        computed_closing_units=computed,
        printed_closing_units=Decimal(printed_closing_units),
    )


def validate_parse_warnings(data: Any) -> None:
    """Treat parser data-quality warnings as a hard import boundary failure."""
    warnings = list(getattr(data, "parse_warnings", None) or [])
    if warnings:
        raise ValueError(
            "casparser reported data-quality warnings; review before import:\n"
            + "\n".join(str(warning) for warning in warnings)
        )


def validate_scheme_unit_balances(
    data: Any, *, investor: str,
) -> dict[tuple[str, str, str], Decimal]:
    """Validate full-history scheme blocks and return printed physical balances."""
    closing_balances = {}
    for folio in data.folios:
        for scheme in folio.schemes:
            if not scheme.isin:
                raise ValueError(f"Scheme has no ISIN: {scheme.scheme}")
            key = (investor, str(folio.folio), str(scheme.isin))
            if key in closing_balances:
                raise ValueError(f"Duplicate CAS scheme block for {key}; review the source statement.")
            opening = Decimal(str(scheme.open))
            closing = Decimal(str(scheme.close))
            if not opening.is_finite() or not closing.is_finite() or closing < 0:
                raise ValueError(f"Invalid CAS unit balance for {key}.")
            # The ledger reconstructs from Transactions alone; opening units
            # without their acquisition history cannot establish factual holdings.
            if opening != 0:
                raise ValueError(
                    f"Non-zero CAS opening balance for {key}: {opening} units. "
                    "Obtain a full-history CAS from the earliest investment."
                )
            result = reconcile_unit_balance(
                opening,
                closing,
                scheme.transactions,
            )
            if not result.passed:
                raise ValueError(
                    "Unit-balance reconciliation failed for "
                    f"folio={folio.folio} scheme={scheme.scheme} isin={scheme.isin}: "
                    f"computed={result.computed_closing_units} "
                    f"printed={result.printed_closing_units}"
                )
            closing_balances[key] = closing
    return closing_balances


def validate_reconstructed_balances(
    printed: Mapping[tuple[str, str, str], Decimal],
    reconstructed: Mapping[tuple[str, str, str], Decimal],
) -> None:
    """Compare exact live units per physical holding, including missing holdings."""
    for key in sorted(printed.keys() | reconstructed.keys()):
        expected = printed.get(key, Decimal(0))
        actual = reconstructed.get(key, Decimal(0))
        if actual != expected:
            raise ValueError(
                f"CAS closing balance mismatch for {key}: "
                f"printed={expected}, reconstructed={actual}. "
                "Neither factual file has been replaced."
            )
