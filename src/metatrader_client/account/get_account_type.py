import MetaTrader5 as mt5

from ..exceptions import AccountInfoError, ConnectionError
from .get_account_info import get_account_info

# mt5's own constants rather than the integers they happen to be. Written out by
# hand they were transcribed backwards - 0 was read as real when it is demo - and
# of all the fields to get wrong, this is the one nobody double-checks: an
# account that says 'demo' is the reason a caller stops asking whether it is safe
# to trade. Naming the constants leaves the numbers to the SDK.
TRADE_MODES = {
    mt5.ACCOUNT_TRADE_MODE_DEMO: "demo",
    mt5.ACCOUNT_TRADE_MODE_CONTEST: "contest",
    mt5.ACCOUNT_TRADE_MODE_REAL: "real",
}


def get_account_type(connection) -> str:
    """
    Get account type (real, demo, or contest).

    Returns:
        str: Account type ("real", "demo", or "contest"), or "unknown (<mode>)"
            if the terminal reports a mode this SDK does not name.

    Raises:
        AccountInfoError: If account type cannot be retrieved.
        ConnectionError: If not connected to terminal.
    """
    trade_mode = get_account_info(connection)["trade_mode"]
    return TRADE_MODES.get(trade_mode, f"unknown ({trade_mode})")
