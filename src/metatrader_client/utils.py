#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Utility functions for MetaTrader MCP Server.

This module provides helper functions for common operations.
"""

import pandas as pd
from datetime import datetime
from typing import List, Dict, Any, Optional, Union, Tuple

from .timezones import to_mt5_datetime, to_output_series


# Tried in order, ahead of ISO 8601, because a bare date has to be recognized as
# a bare date: only then does it get widened to cover the whole day.
DATE_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d")


def parse_date(date_str: Union[str, datetime], is_to_date: bool = False) -> datetime:
    """Coerce a date string or datetime into the encoding mt5 expects.

    Accepts ISO 8601, 'YYYY-MM-DD HH:MM' and 'YYYY-MM-DD'. A date without an
    offset is read in the output timezone; see ``metatrader_client.timezones``.
    A bare 'YYYY-MM-DD' is widened to cover the whole day: start of day for a
    range start, end of day for a range end.

    Args:
        date_str: The date to read, as a string or a datetime.
        is_to_date: Whether this ends a range, which decides how a bare date is
            widened (default: False).

    Returns:
        datetime: The server's wall clock for that instant, labelled UTC.

    Raises:
        ValueError: If the string matches no recognized format.
    """
    if isinstance(date_str, datetime):
        return to_mt5_datetime(date_str)

    for fmt in DATE_FORMATS:
        try:
            moment = datetime.strptime(date_str, fmt)
        except ValueError:
            continue
        if fmt == "%Y-%m-%d":
            moment = moment.replace(hour=23, minute=59) if is_to_date else moment.replace(hour=0, minute=0)
        return to_mt5_datetime(moment)

    try:
        # Last, and given the whole string: the tools advertise ISO 8601 and an
        # assistant sends it by reflex, offset and all.
        return to_mt5_datetime(datetime.fromisoformat(date_str))
    except (ValueError, TypeError):
        raise ValueError(
            f"Invalid date format: {date_str}. Expected ISO 8601, 'yyyy-MM-dd HH:mm' or 'yyyy-MM-dd'"
        )


def validate_limit(limit: Optional[int]) -> Optional[int]:
    """Check a row limit, which must be a positive integer or None.

    Args:
        limit: The requested cap on rows.

    Returns:
        Optional[int]: The limit, unchanged.

    Raises:
        ValueError: If it is not a positive integer.
    """
    if limit is None:
        return None
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError(f"Expected an integer limit, got {type(limit).__name__}")
    if limit < 1:
        raise ValueError(f"Expected a limit of at least 1, got {limit}")
    return limit


def convert_positions_to_dataframe(
    positions: Any,
    columns_mapping: Optional[Dict[str, str]] = None,
    sort_by: Optional[str] = "time",
    ascending: bool = False,
    enhance_order_types: bool = True
) -> pd.DataFrame:
    """
    Convert MetaTrader5 positions to a pandas DataFrame with selected fields.
    
    Args:
        positions: MetaTrader5 positions (tuple of named tuples)
        columns_mapping: Dictionary mapping original column names to new names
                        Default mapping handles common position fields
        sort_by: Column name to sort by (after renaming)
        ascending: Sort order (True for ascending, False for descending)
        enhance_order_types: Whether to convert numeric order types to human-readable strings
        
    Returns:
        pd.DataFrame: DataFrame with selected and renamed columns
    """
    # Return empty DataFrame if positions is None or empty
    if positions is None or len(positions) == 0:
        # Create empty DataFrame with expected columns
        default_columns = ['id', 'time', 'symbol', 'type', 'volume', 
                          'open', 'stop_loss', 'take_profit', 'profit']
        return pd.DataFrame(columns=default_columns)
    
    # Default columns mapping if not provided
    if columns_mapping is None:
        columns_mapping = {
            'ticket': 'id',
            'time': 'time',
            'symbol': 'symbol',
            'type': 'type',
            'volume': 'volume',
            'price_open': 'open',
            'sl': 'stop_loss',
            'tp': 'take_profit',
            'profit': 'profit'
        }
    
    # Convert named tuples to list of dictionaries
    positions_list = [position._asdict() for position in positions]
    
    # Create DataFrame from positions list
    df = pd.DataFrame(positions_list)
    
    # If DataFrame is empty, return empty DataFrame with expected columns
    if df.empty:
        return pd.DataFrame(columns=list(columns_mapping.values()))
    
    # Create a new DataFrame with only available columns
    result = pd.DataFrame()
    
    # Check each column and add it if available
    for original_col, new_col in columns_mapping.items():
        if original_col in df.columns:
            result[new_col] = df[original_col]
        else:
            # Add empty column for missing data
            result[new_col] = None
    
    # Convert time from MT5 time integer to DataFrame suitable time format
    if 'time' in result.columns and result['time'].notna().any():
        result['time'] = to_output_series(result['time'])


    # Sort the DataFrame if sort_by is provided
    if sort_by is not None and sort_by in result.columns:
        result = result.sort_values(by=sort_by, ascending=ascending)
    
    # Enhance order types if requested
    if enhance_order_types and 'type' in result.columns and not result.empty:
        result = enhance_dataframe_order_types(result)
    
    return result


def enhance_dataframe_order_types(
    df: pd.DataFrame,
    type_column: str = 'type',
    preserve_original: bool = True,
    original_column: str = 'type_code'
) -> pd.DataFrame:
    """
    Enhance a DataFrame by converting numeric order type codes to human-readable strings.
    
    Args:
        df: DataFrame containing order type codes
        type_column: Name of the column containing order type codes
        preserve_original: Whether to preserve the original numeric codes
        original_column: Name of the column to store original numeric codes if preserved
        
    Returns:
        pd.DataFrame: Enhanced DataFrame with human-readable order types
    """
    from .types import OrderType
    
    # Return original DataFrame if it's empty or doesn't have the type column
    if df.empty or type_column not in df.columns:
        return df
    
    # Create a copy to avoid modifying the original DataFrame
    result = df.copy()
    
    # Store original values if requested
    if preserve_original:
        result[original_column] = result[type_column]
    
    # Convert numeric codes to human-readable strings using our enhanced OrderType Enum
    result[type_column] = result[type_column].map(
        lambda x: OrderType.to_string(x) if pd.notna(x) else x
    )
    
    return result


def enhance_dataframe_order_states(
    df: pd.DataFrame,
    state_column: str = 'state',
    preserve_original: bool = True,
    original_column: str = 'state_code'
) -> pd.DataFrame:
    """
    Enhance a DataFrame by converting numeric order state codes to human-readable strings.
    
    Args:
        df: DataFrame containing order state codes
        state_column: Name of the column containing order state codes
        preserve_original: Whether to preserve the original numeric codes
        original_column: Name of the column to store original numeric codes if preserved
        
    Returns:
        pd.DataFrame: Enhanced DataFrame with human-readable order states
    """
    from .types import OrderState
    
    # Return original DataFrame if it's empty or doesn't have the state column
    if df.empty or state_column not in df.columns:
        return df
    
    # Create a copy to avoid modifying the original DataFrame
    result = df.copy()
    
    # Store original values if requested
    if preserve_original:
        result[original_column] = result[state_column]
    
    # Convert numeric codes to human-readable strings using our enhanced OrderState Enum
    result[state_column] = result[state_column].map(
        lambda x: OrderState.to_string(x) if pd.notna(x) else x
    )
    
    return result


def enhance_dataframe_order_filling(
    df: pd.DataFrame,
    filling_column: str = 'type_filling',
    preserve_original: bool = True,
    original_column: str = 'filling_code'
) -> pd.DataFrame:
    """
    Enhance a DataFrame by converting numeric order filling codes to human-readable strings.
    
    Args:
        df: DataFrame containing order filling codes
        filling_column: Name of the column containing order filling codes
        preserve_original: Whether to preserve the original numeric codes
        original_column: Name of the column to store original numeric codes if preserved
        
    Returns:
        pd.DataFrame: Enhanced DataFrame with human-readable order filling types
    """
    from .types import OrderFilling
    
    # Return original DataFrame if it's empty or doesn't have the filling column
    if df.empty or filling_column not in df.columns:
        return df
    
    # Create a copy to avoid modifying the original DataFrame
    result = df.copy()
    
    # Store original values if requested
    if preserve_original:
        result[original_column] = result[filling_column]
    
    # Convert numeric codes to human-readable strings using our enhanced OrderFilling Enum
    result[filling_column] = result[filling_column].map(
        lambda x: OrderFilling.to_string(x) if pd.notna(x) else x
    )
    
    return result


def enhance_dataframe_order_lifetime(
    df: pd.DataFrame,
    lifetime_column: str = 'type_time',
    preserve_original: bool = True,
    original_column: str = 'lifetime_code'
) -> pd.DataFrame:
    """
    Enhance a DataFrame by converting numeric order lifetime codes to human-readable strings.
    
    Args:
        df: DataFrame containing order lifetime codes
        lifetime_column: Name of the column containing order lifetime codes
        preserve_original: Whether to preserve the original numeric codes
        original_column: Name of the column to store original numeric codes if preserved
        
    Returns:
        pd.DataFrame: Enhanced DataFrame with human-readable order lifetime types
    """
    from .types import OrderTime
    
    # Return original DataFrame if it's empty or doesn't have the lifetime column
    if df.empty or lifetime_column not in df.columns:
        return df
    
    # Create a copy to avoid modifying the original DataFrame
    result = df.copy()
    
    # Store original values if requested
    if preserve_original:
        result[original_column] = result[lifetime_column]
    
    # Convert numeric codes to human-readable strings using our enhanced OrderTime Enum
    result[lifetime_column] = result[lifetime_column].map(
        lambda x: OrderTime.to_string(x) if pd.notna(x) else x
    )
    
    return result


def convert_orders_to_dataframe(
    orders: Any,
    columns_mapping: Optional[Dict[str, str]] = None,
    sort_by: Optional[str] = "time_setup",
    ascending: bool = False,
    enhance_order_types: bool = True,
    enhance_order_states: bool = True,
    enhance_order_filling: bool = True,
    enhance_order_lifetime: bool = True
) -> pd.DataFrame:
    """
    Convert MetaTrader5 pending orders to a pandas DataFrame with selected fields.
    
    Args:
        orders: MetaTrader5 orders (tuple of named tuples)
        columns_mapping: Dictionary mapping original column names to new names
                        Default mapping handles common order fields
        sort_by: Column name to sort by (after renaming)
        ascending: Sort order (True for ascending, False for descending)
        enhance_order_types: Whether to convert numeric order types to human-readable strings
        enhance_order_states: Whether to convert numeric order states to human-readable strings
        enhance_order_filling: Whether to convert numeric order filling types to human-readable strings
        enhance_order_lifetime: Whether to convert numeric order lifetime types to human-readable strings
        
    Returns:
        pd.DataFrame: DataFrame with selected and renamed columns
    """
    # Return empty DataFrame if orders is None or empty
    if orders is None or len(orders) == 0:
        # Create empty DataFrame with expected columns
        default_columns = ['id', 'time', 'symbol', 'type', 'volume', 
                          'open', 'stop_loss', 'take_profit', 'state', 'type_time', 'expiration']
        return pd.DataFrame(columns=default_columns)
    
    # Default columns mapping if not provided
    if columns_mapping is None:
        columns_mapping = {
            'ticket': 'id',
            'time_setup': 'time',
            'symbol': 'symbol',
            'type': 'type',
            'volume_current': 'volume',
            'price_open': 'open',
            'sl': 'stop_loss',
            'tp': 'take_profit',
            'state': 'state',
            'type_time': 'type_time',
            'type_filling': 'type_filling',
            'time_expiration': 'expiration'
        }
    
    # Use the existing conversion function with the specific mapping
    result = convert_positions_to_dataframe(
        orders,
        columns_mapping=columns_mapping,
        sort_by=sort_by,
        ascending=ascending,
        enhance_order_types=enhance_order_types
    )
    
    # Additionally enhance order states if requested
    if enhance_order_states and not result.empty and 'state' in result.columns:
        result = enhance_dataframe_order_states(result)
    
    # Additionally enhance order filling types if requested
    if enhance_order_filling and not result.empty and 'type_filling' in result.columns:
        result = enhance_dataframe_order_filling(result)
    
    # Additionally enhance order lifetime types if requested
    if enhance_order_lifetime and not result.empty and 'type_time' in result.columns:
        result = enhance_dataframe_order_lifetime(result)

    # Remove unnecessary fields
    for field in ['type_code', 'state_code', 'filling_code', 'lifetime_code']:
        if field in result.columns:
            result.drop(columns=[field], inplace=True)
    
    return result
