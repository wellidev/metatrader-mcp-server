"""Unit tests for timezone resolution.

No live MetaTrader 5 connection needed: these exercise the pure conversion
between the terminal's clock and the caller's, driven by environment variables.
"""

from datetime import datetime, timezone

import pandas as pd
import pytest

from metatrader_client.timezones import (
    OUTPUT_TIMEZONE_ENV,
    SERVER_TIMEZONE_ENV,
    output_timezone,
    output_timezone_name,
    server_timezone,
    to_mt5_datetime,
    to_output_datetime,
    to_output_series,
)


def server_epoch(wall_clock: str) -> int:
    """The raw value mt5 reports for a given server wall clock.

    The terminal encodes its own wall clock as if it were UTC, so this is the
    number the API hands back for that reading - see to_output_series.
    """
    return int(pd.Timestamp(wall_clock, tz="UTC").timestamp())


@pytest.fixture
def zones(monkeypatch):
    """Set both zones. Riga keeps DST, Sao Paulo does not - the offset between
    them changes across the year, which is exactly what these tests probe."""
    def configure(server="Europe/Riga", output="America/Sao_Paulo"):
        monkeypatch.setenv(SERVER_TIMEZONE_ENV, server)
        monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, output)
    return configure


# --- resolving the zones ----------------------------------------------------

def test_server_timezone_defaults_to_utc(monkeypatch):
    monkeypatch.delenv(SERVER_TIMEZONE_ENV, raising=False)
    assert datetime(2026, 1, 1, tzinfo=server_timezone()).utcoffset().total_seconds() == 0


def test_output_timezone_defaults_to_utc(monkeypatch):
    monkeypatch.delenv(OUTPUT_TIMEZONE_ENV, raising=False)
    assert datetime(2026, 1, 1, tzinfo=output_timezone()).utcoffset().total_seconds() == 0


def test_output_timezone_reads_the_environment(monkeypatch):
    monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, "America/Sao_Paulo")
    assert datetime(2026, 1, 1, tzinfo=output_timezone()).utcoffset().total_seconds() == -3 * 3600


def test_server_timezone_reads_the_environment(monkeypatch):
    monkeypatch.setenv(SERVER_TIMEZONE_ENV, "Europe/Riga")
    assert datetime(2026, 1, 1, tzinfo=server_timezone()).utcoffset().total_seconds() == 2 * 3600


def test_a_blank_value_falls_back_to_utc(monkeypatch):
    monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, "")
    assert output_timezone_name() == "UTC"


def test_an_unknown_zone_names_the_variable_and_the_value(monkeypatch):
    monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, "America/Sao Paulo")
    with pytest.raises(ValueError) as raised:
        output_timezone()
    assert OUTPUT_TIMEZONE_ENV in str(raised.value)
    assert "America/Sao Paulo" in str(raised.value)


def test_an_offset_is_not_accepted_as_a_zone(monkeypatch):
    """A fixed offset cannot represent DST, so it is refused rather than
    silently producing wrong wall clocks for half the year."""
    monkeypatch.setenv(SERVER_TIMEZONE_ENV, "UTC+3")
    with pytest.raises(ValueError):
        server_timezone()


def test_output_timezone_name_reports_the_configured_zone(monkeypatch):
    monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, "America/Sao_Paulo")
    assert output_timezone_name() == "America/Sao_Paulo"


# --- terminal clock -> caller's clock ---------------------------------------

def test_to_output_series_converts_from_the_server_zone(zones):
    zones()
    # 12:00 on the terminal in January is UTC+2, so 10:00 UTC, so 07:00 in Sao Paulo.
    converted = to_output_series(pd.Series([server_epoch("2026-01-15 12:00")]))
    assert converted.iloc[0] == pd.Timestamp("2026-01-15 07:00", tz="America/Sao_Paulo")


def test_to_output_series_follows_dst_on_the_server(zones):
    """Same wall clock on the terminal, six months apart. Riga is UTC+2 in
    January and UTC+3 in July, so the two must not land on the same hour."""
    zones()
    converted = to_output_series(pd.Series([
        server_epoch("2026-01-15 12:00"),
        server_epoch("2026-07-15 12:00"),
    ]))
    assert converted.iloc[0].hour == 7
    assert converted.iloc[1].hour == 6


def test_to_output_series_defaults_to_utc_in_and_out(monkeypatch):
    monkeypatch.delenv(SERVER_TIMEZONE_ENV, raising=False)
    monkeypatch.delenv(OUTPUT_TIMEZONE_ENV, raising=False)
    converted = to_output_series(pd.Series([server_epoch("2026-01-15 12:00")]))
    assert converted.iloc[0] == pd.Timestamp("2026-01-15 12:00", tz="UTC")


def test_to_output_series_leaves_an_empty_series_usable(zones):
    zones()
    assert to_output_series(pd.Series([], dtype="int64")).empty


def test_to_output_datetime_converts_a_single_timestamp(zones):
    zones()
    converted = to_output_datetime(server_epoch("2026-01-15 12:00"))
    assert converted == datetime(2026, 1, 15, 10, 0, tzinfo=timezone.utc)
    assert converted.hour == 7


# --- caller's clock -> what the terminal expects -----------------------------

def test_to_mt5_datetime_reads_a_naive_date_in_the_output_zone(zones):
    zones()
    # 07:00 in Sao Paulo is 10:00 UTC, which the terminal calls 12:00.
    assert to_mt5_datetime(datetime(2026, 1, 15, 7, 0)) == datetime(
        2026, 1, 15, 12, 0, tzinfo=timezone.utc
    )


def test_to_mt5_datetime_respects_an_explicit_offset(zones):
    zones()
    assert to_mt5_datetime(datetime(2026, 1, 15, 10, 0, tzinfo=timezone.utc)) == datetime(
        2026, 1, 15, 12, 0, tzinfo=timezone.utc
    )


def test_to_mt5_datetime_defaults_to_passing_the_wall_clock_through(monkeypatch):
    monkeypatch.delenv(SERVER_TIMEZONE_ENV, raising=False)
    monkeypatch.delenv(OUTPUT_TIMEZONE_ENV, raising=False)
    assert to_mt5_datetime(datetime(2026, 1, 15, 12, 0)) == datetime(
        2026, 1, 15, 12, 0, tzinfo=timezone.utc
    )


def test_to_mt5_datetime_round_trips_with_to_output_datetime(zones):
    """What the caller asks for and what comes back must name the same instant."""
    zones()
    asked = datetime(2026, 7, 15, 9, 30)
    epoch = int(to_mt5_datetime(asked).timestamp())
    assert to_output_datetime(epoch).replace(tzinfo=None) == asked


# --- one timestamp, one answer ----------------------------------------------
#
# A tick and a bar carrying the same reading must come back as the same
# instant. They took different code paths, and the paths disagreed on the hour
# a spring-forward skips: one shifted past the gap, the other kept the reading
# and resolved it an offset away.

def test_a_reading_in_a_spring_forward_gap_agrees_with_the_series(zones):
    zones()
    # Riga goes 03:00 -> 04:00 on 2026-03-29, so 03:30 is a reading its clock
    # never shows.
    epoch = server_epoch("2026-03-29 03:30")
    assert to_output_datetime(epoch) == to_output_series(pd.Series([epoch])).iloc[0]


def test_an_ordinary_reading_agrees_with_the_series(zones):
    zones()
    epoch = server_epoch("2026-01-15 12:00")
    assert to_output_datetime(epoch) == to_output_series(pd.Series([epoch])).iloc[0]


def test_a_repeated_hour_agrees_with_the_series(zones):
    zones()
    # Riga shows 03:30 twice on 2026-10-25; both paths take the first.
    epoch = server_epoch("2026-10-25 03:30")
    assert to_output_datetime(epoch) == to_output_series(pd.Series([epoch])).iloc[0]
