"""Timezone resolution between the terminal's clock and the caller's.

MetaTrader 5 keeps time in the broker's own zone and encodes it as if it were
UTC: a bar opened at 12:00 on a UTC+3 server arrives as the epoch value for
12:00 UTC. Nothing in the API says which zone that is, so it is configuration:

    MT5_SERVER_TIMEZONE   the broker's zone, e.g. 'Europe/Riga' (default 'UTC')
    MT5_TIMEZONE          the zone to read and write dates in (default 'UTC')

Both take IANA zone names rather than fixed offsets. A broker on EET moves
between UTC+2 and UTC+3 during the year, so a fixed offset would render half of
any long history with the wrong wall clock; a named zone resolves DST per
timestamp.

The dates we hand back to the terminal need the same encoding it uses: the
server wall clock, labelled UTC, so that the POSIX timestamp mt5 reads off it
matches the values it compares against. That is what to_mt5_datetime builds.
"""

import os
from datetime import datetime, timezone
from functools import lru_cache
from typing import Union
from zoneinfo import ZoneInfo

import pandas as pd

SERVER_TIMEZONE_ENV = "MT5_SERVER_TIMEZONE"
OUTPUT_TIMEZONE_ENV = "MT5_TIMEZONE"

DEFAULT_TIMEZONE = "UTC"


def server_timezone() -> ZoneInfo:
    """The zone the terminal stamps its timestamps in."""
    return _zone(SERVER_TIMEZONE_ENV, server_timezone_name())


def output_timezone() -> ZoneInfo:
    """The zone dates are returned in, and bare input dates are read in."""
    return _zone(OUTPUT_TIMEZONE_ENV, output_timezone_name())


def server_timezone_name() -> str:
    """The configured server zone name, as written in the environment."""
    return os.getenv(SERVER_TIMEZONE_ENV) or DEFAULT_TIMEZONE


def output_timezone_name() -> str:
    """The configured output zone name, as written in the environment."""
    return os.getenv(OUTPUT_TIMEZONE_ENV) or DEFAULT_TIMEZONE


def validate_timezones() -> None:
    """Resolve both zones now.

    A mistyped zone name is a startup problem, not a problem for whichever
    request first happens to carry a date.

    Raises:
        ValueError: If either zone name is not a known IANA zone.
    """
    server_timezone()
    output_timezone()


def to_output_series(epoch_seconds: pd.Series) -> pd.Series:
    """Convert a column of mt5 timestamps into the output zone.

    Args:
        epoch_seconds: Raw 'time' values as mt5 reports them.

    Returns:
        pd.Series: Timezone-aware timestamps in the output zone.
    """
    server_wall_clock = pd.to_datetime(epoch_seconds, unit="s")
    return (
        server_wall_clock
        # The value is a wall clock reading, not an instant, so it is labelled
        # rather than converted. An hour that the server zone repeats over a DST
        # change is read as the first of the two; one it skips shifts forward.
        .dt.tz_localize(server_timezone(), ambiguous=True, nonexistent="shift_forward")
        .dt.tz_convert(output_timezone())
    )


def to_output_datetime(epoch_seconds: Union[int, float]) -> datetime:
    """Convert a single mt5 timestamp into the output zone.

    Delegates to the series conversion rather than repeating it. The two used to
    be separate implementations and disagreed on the hour a spring-forward
    skips, so a tick and a bar carrying the same reading came back an offset
    apart - a difference decided by nothing but which call the caller made.
    """
    return to_output_series(pd.Series([epoch_seconds])).iloc[0].to_pydatetime()


def to_mt5_datetime(moment: datetime) -> datetime:
    """Encode a date the way the terminal expects to receive it.

    A date without an offset is read in the output zone - what the caller sees
    is what the caller can ask for. One with an offset is taken at face value.

    Args:
        moment: The date to convert, naive or timezone-aware.

    Returns:
        datetime: The server's wall clock for that instant, labelled UTC so mt5
        reads the POSIX timestamp it compares its own timestamps against.
    """
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=output_timezone())
    return moment.astimezone(server_timezone()).replace(tzinfo=timezone.utc)


@lru_cache(maxsize=None)
def _zone(variable: str, name: str) -> ZoneInfo:
    """Resolve a zone name, cached by name so a changed environment is picked up."""
    try:
        return ZoneInfo(name)
    except Exception as error:
        raise ValueError(
            f"{variable}={name!r} is not a valid IANA timezone name. "
            f"Use a zone such as 'Europe/Riga' or 'America/Sao_Paulo' - a fixed "
            f"offset like 'UTC+3' cannot represent daylight saving time."
        ) from error
