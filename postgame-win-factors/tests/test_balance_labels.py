from __future__ import annotations

from postgame_win_factors.balance_labels import red_won_from_balance_input, red_won_from_export_row

RED = "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"
BLUE = "7a0f700f-f64b-4d49-9e2c-fa13882a01d6"

BALANCE = [
    {"specs": [{"uuid": BLUE, "off": False}]},
    {"specs": [{"uuid": RED, "off": False}]},
]


def _input(*, red_won: bool) -> dict:
    if red_won:
        return {
            "winners": [{"uuid": RED}],
            "losers": [{"uuid": BLUE}],
        }
    return {
        "winners": [{"uuid": BLUE}],
        "losers": [{"uuid": RED}],
    }


def test_red_won_from_balance_input():
    assert red_won_from_balance_input(BALANCE, _input(red_won=True)) is True
    assert red_won_from_balance_input(BALANCE, _input(red_won=False)) is False


def test_red_won_from_export_row_uses_label():
    row = {
        "export_valid": True,
        "label": {"team0_won": True},
        "balance": BALANCE,
        "input": _input(red_won=False),
    }
    assert red_won_from_export_row(row) is False
