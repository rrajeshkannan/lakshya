from decimal import Decimal as D

import pytest

from lts.models import FormationIntentRow, TargetFormation, TransitionDisposition
from lts.allocation_cascade import TransitionSlice
from lts.monthly_investment import build_monthly_investments, load_monthly_commitments


def row(purpose, isin, weight, capital="0"):
    return FormationIntentRow(purpose, isin, D(capital), D(weight))


def test_monthly_uses_frozen_weights_and_full_purpose_budgets():
    formation = TargetFormation((row("A", "X", ".6"), row("A", "Y", ".4"), row("B", "X", "1")))
    result = build_monthly_investments(formation, {"A": D("40000"), "B": D("35000")}, (), {})
    actual = {(r.investor, r.purpose, r.isin): r.amount for r in result}
    assert actual == {(investor, purpose, isin): D(amount)
                      for investor in ("Amma", "Appanna")
                      for purpose, isin, amount in (("A", "X", "12000"), ("A", "Y", "8000"), ("B", "X", "17500"))}
    assert len({(r.investor, r.folio, r.isin, r.slice) for r in result}) == 6
    assert all(r.slice == "slice-1" and r.folio.startswith("NEW_FOLIO_") for r in result)


def test_odd_paisa_rounding_preserves_each_purpose_and_family_split():
    formation = TargetFormation((row("A", "X", ".5"), row("A", "Y", ".5"),
                                 row("B", "X", "1"), row("C", "Y", "1")))
    commitments = {"A": D(".03"), "B": D(".01"), "C": D(".01")}
    result = build_monthly_investments(formation, commitments, (), {})
    assert {name: sum((r.amount for r in result if r.purpose == name), D(0)) for name in commitments} == commitments
    assert sum((r.amount for r in result if r.investor == "Amma"), D(0)) == D(".02")
    assert sum((r.amount for r in result if r.investor == "Appanna"), D(0)) == D(".03")
    assert result == build_monthly_investments(formation, commitments, (), {})
    assert all(r.amount >= 0 for r in result)


def test_projected_shared_folio_not_reused_for_recurring_funding():
    formation = TargetFormation((row("A", "X", "1"), row("B", "X", "1")))
    slices = tuple(TransitionSlice("Amma", "F", "X", "Amma", "F", "X",
                                   f"slice-{i}", purpose, TransitionDisposition.RETAIN,
                                   False, D(50), D(1), D(100), D(100))
                   for i, purpose in enumerate(("A", "B"), start=1))
    result = build_monthly_investments(formation, {"A": D(100), "B": D(0)},
                                       slices, {("Amma", "A", "X"): "F"})
    assert len(result) == 2 and all(r.folio.startswith("NEW_FOLIO_") for r in result)
    assert all(r.purpose == "A" for r in result)


def test_existing_dedicated_folio_reused_and_zero_monthly_budget_yields_no_rows():
    formation = TargetFormation((row("A", "X", "1"),))
    directory = {("Amma", "A", "X"): "F"}
    assert build_monthly_investments(formation, {"A": D(0)}, (), directory) == ()
    result = build_monthly_investments(formation, {"A": D(100)}, (), directory)
    assert next(r for r in result if r.investor == "Amma").folio == "F"


@pytest.mark.parametrize("value", ["-1", "NaN", "0.001"])
def test_invalid_monthly_commitment_is_not_silently_rounded(tmp_path, value):
    path = tmp_path / "purpose.csv"
    path.write_text("name,due,desired,monthly_plan\nA,NA,," + value + "\n")
    with pytest.raises(ValueError):
        load_monthly_commitments(path)


def test_even_paisa_line_splits_equally_after_odd_paisa_line():
    formation = TargetFormation((row("A", "X", "1"), row("B", "X", "1"), row("C", "X", "1")))
    result = build_monthly_investments(formation, {"A": D(".01"), "B": D(".02"), "C": D(".01")}, (), {})
    assert {r.investor: r.amount for r in result if r.purpose == "B"} == {"Amma": D(".01"), "Appanna": D(".01")}
    assert sum((r.amount for r in result if r.investor == "Amma"), D(0)) == D(".02")
    assert sum((r.amount for r in result if r.investor == "Appanna"), D(0)) == D(".02")
