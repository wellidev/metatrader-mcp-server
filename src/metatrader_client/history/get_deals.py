from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta, timezone
import logging

import MetaTrader5 as mt5  # type: ignore
# pylint: disable=no-member
from ..exceptions import DealsHistoryError, ConnectionError
from ..utils import parse_date

logger = logging.getLogger("MT5History")

def get_deals(
    connection,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    group: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Get historical deals.
    """
    if not connection.is_connected():
        raise ConnectionError("Not connected to MetaTrader 5 terminal.")
    deals = None
    logger.debug(f"Retrieving deals with parameters: from_date={from_date}, to_date={to_date}, group={group}")
    
    try:
        # Every date the terminal sees is encoded for the server's clock: a
        # date read in one zone and compared against another silently shifts
        # the whole range by the offset between them.
        if from_date is None:
            from_date = datetime.now(timezone.utc) - timedelta(days=30)
        if to_date is None:
            to_date = datetime.now(timezone.utc)

        # The same parser the candles use, so 'YYYY-MM-DD' means the same range
        # on both: a bare end date covers the day it names rather than stopping
        # at its midnight and dropping it.
        from_date = parse_date(from_date)
        to_date = parse_date(to_date, is_to_date=True)

        logger.debug(f"Retrieving deals by date range: {from_date} to {to_date}")
        if group is not None:
            deals = mt5.history_deals_get(from_date, to_date, group=group)
        else:
            deals = mt5.history_deals_get(from_date, to_date)
    except Exception as e:
        error_code = -1
        if hasattr(mt5, 'last_error'):
            error = mt5.last_error()
            if error and len(error) > 1:
                error_code = error[0]
        msg = f"Failed to retrieve deals history: {str(e)}"
        logger.error(msg)
        raise DealsHistoryError(msg, error_code)
    if deals is None:
        error = mt5.last_error()
        msg = f"Failed to retrieve deals history: {error[1]}"
        logger.error(msg)
        raise DealsHistoryError(msg, error[0])
    if len(deals) == 0:
        logger.info("No deals found with the specified parameters.")
        return []
    result = [deal._asdict() for deal in deals]
    logger.debug(f"Retrieved {len(result)} deals.")
    return result
