from decimal import Decimal as D
from lts.additional_investment import build_additional_investments


def test_odd_paisa_two_funds_never_create_negative_final_line():
    rows=build_additional_investments({("A","X"):D(".030000001"),("B","Y"):D(".000000001")},D(".03"),(),{})
    assert all(row.amount>=0 for row in rows)
    assert sum(row.amount for row in rows)==D(".03")
    totals={i:sum(row.amount for row in rows if row.investor==i) for i in ("Amma","Appanna")}
    assert abs(totals["Amma"]-totals["Appanna"])==D(".01")
