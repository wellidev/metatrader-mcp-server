"""Unit tests for account type resolution.

No live MetaTrader 5 connection needed: get_account_type reads a single field of
get_account_info, so that field is all these have to supply.
"""

from importlib import import_module

import MetaTrader5 as mt5
import pytest

from metatrader_client.account.get_account_type import get_account_type

# The package re-exports the function under the module's own name, so plain
# `import ... as module` would hand back the function. Ask for the module.
module = import_module("metatrader_client.account.get_account_type")


@pytest.fixture
def reports(monkeypatch):
    """Make the terminal report a given trade_mode."""
    def configure(trade_mode):
        monkeypatch.setattr(module, "get_account_info",
                            lambda connection: {"trade_mode": trade_mode})
    return configure


def test_mode_zero_is_demo(reports):
    # The bug this replaces read 0 as real. A demo account announcing itself as
    # real is the one wrong answer here that nobody questions.
    reports(0)

    assert get_account_type(object()) == "demo"


def test_mode_two_is_real(reports):
    reports(2)

    assert get_account_type(object()) == "real"


def test_mode_one_is_contest(reports):
    reports(1)

    assert get_account_type(object()) == "contest"


def test_unknown_mode_is_reported_rather_than_guessed(reports):
    reports(9)

    assert get_account_type(object()) == "unknown (9)"


def test_the_numbers_are_the_ones_the_sdk_uses():
    """Pin the mapping to the SDK, so a renumbering breaks here and not in a
    dashboard that quietly labels a live account 'demo'."""
    assert (mt5.ACCOUNT_TRADE_MODE_DEMO,
            mt5.ACCOUNT_TRADE_MODE_CONTEST,
            mt5.ACCOUNT_TRADE_MODE_REAL) == (0, 1, 2)
