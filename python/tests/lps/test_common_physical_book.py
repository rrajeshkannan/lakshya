from datetime import date
from decimal import Decimal as D

import pytest

from lps.positions import Position, PositionId, physical_position_totals, physical_transaction_totals, validate_physical_book
from lps.purpose_capital import aggregate_purpose_capital, exact_purpose_capital_from_positions
from lps.position_persistence import write_positions
from lps.transactions import Transaction


def test_common_aggregation_distinguishes_physical_wealth_and_purpose(tmp_path):
    a=Position(PositionId("Amma","F1","X","slice-1"),D(4),D(10),D(40),"A")
    b=Position(PositionId("Amma","F1","X","slice-2"),D(6),D(10),D(60),"B")
    zero=Position(PositionId("Amma","OLD","X"),D(0),purpose="Closed")
    transaction=Transaction(date(2026,9,1),"Purchase","Amma","F1","X",D(10),None,None,"test")
    rows=[a,b,zero]
    assert physical_position_totals(rows)==physical_transaction_totals([transaction])=={("Amma","F1","X"):D(10)}
    validate_physical_book(rows,[transaction])
    path=tmp_path/"positions.csv"
    write_positions(path,rows)
    assert aggregate_purpose_capital(rows)==exact_purpose_capital_from_positions(path)=={"A":D(40),"B":D(60)}
    with pytest.raises(ValueError,match="Duplicate"):
        validate_physical_book([a,a,b],[transaction])
    with pytest.raises(ValueError,match="disagree"):
        validate_physical_book([a],[transaction])
