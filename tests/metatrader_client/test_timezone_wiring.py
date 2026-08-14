"""Tests that every date crossing the SDK boundary goes through the zone config.

The SDK is stubbed out: what matters here is the encoding of the dates handed
to it and the zone of the dates handed back, not the data itself. The zones are
pinned to a server on Europe/Riga (DST, UTC+2 in January) and a caller on
America/Sao_Paulo (no DST, UTC-3), so a mistake in either direction shows up as
a different hour rather than cancelling out.
"""

from collections import namedtuple
from datetime import datetime, timezone
from importlib import import_module
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from metatrader_client.market import get_candles_latest
from metatrader_client.market.get_candles_by_date import parse_date
from metatrader_client.market.get_symbol_price import get_symbol_price
from metatrader_client.utils import convert_positions_to_dataframe
from metatrader_client.history.get_deals import get_deals
from metatrader_client.history.get_orders import get_orders
from metatrader_client.history.get_deals_as_dataframe import get_deals_as_dataframe
from metatrader_client.history.get_orders_as_dataframe import get_orders_as_dataframe
from metatrader_client.timezones import OUTPUT_TIMEZONE_ENV, SERVER_TIMEZONE_ENV

latest_module = import_module("metatrader_client.market.get_candles_latest")
price_module = import_module("metatrader_client.market.get_symbol_price")
common = import_module("metatrader_client.market._candles_common")
deals_source = import_module("metatrader_client.history.get_deals")
orders_source = import_module("metatrader_client.history.get_orders")
deals_frame = import_module("metatrader_client.history.get_deals_as_dataframe")
orders_frame = import_module("metatrader_client.history.get_orders_as_dataframe")

SERVER = "Europe/Riga"
OUTPUT = "America/Sao_Paulo"


def server_epoch(wall_clock: str) -> int:
    """The raw value mt5 reports for a given server wall clock."""
    return int(pd.Timestamp(wall_clock, tz="UTC").timestamp())


# 12:00 on the terminal in January is 10:00 UTC is 07:00 in Sao Paulo.
JANUARY_NOON = server_epoch("2026-01-15 12:00")


@pytest.fixture(autouse=True)
def zones(monkeypatch):
    monkeypatch.setenv(SERVER_TIMEZONE_ENV, SERVER)
    monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, OUTPUT)


class FakeConnection:
    def is_connected(self):
        return True


# --- dates going out: candles ------------------------------------------------

def test_a_bare_from_date_starts_the_day_in_the_output_zone():
    # Midnight in Sao Paulo is 03:00 UTC, which the terminal calls 05:00.
    assert parse_date("2026-01-15") == datetime(2026, 1, 15, 5, 0, tzinfo=timezone.utc)


def test_a_bare_to_date_still_covers_the_whole_day():
    assert parse_date("2026-01-15", is_to_date=True) == datetime(
        2026, 1, 16, 4, 59, tzinfo=timezone.utc
    )


def test_a_date_with_an_explicit_offset_is_taken_at_face_value():
    asked = datetime(2026, 1, 15, 10, 0, tzinfo=timezone.utc)
    assert parse_date(asked) == datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)


# --- the ISO 8601 the tools advertise ---------------------------------------
#
# The docstrings promise ISO 8601 and an assistant will send it by reflex. Only
# two strptime formats were accepted, so every ISO form raised instead.

def test_an_iso_date_is_read_in_the_output_zone():
    # 09:00 in Sao Paulo is 12:00 UTC, which the terminal calls 14:00.
    assert parse_date("2026-01-15T09:00") == datetime(2026, 1, 15, 14, 0, tzinfo=timezone.utc)


def test_an_iso_date_with_an_offset_is_taken_at_face_value():
    assert parse_date("2026-01-15T10:00:00+00:00") == datetime(
        2026, 1, 15, 12, 0, tzinfo=timezone.utc
    )


def test_an_iso_date_with_a_z_suffix_is_taken_at_face_value():
    assert parse_date("2026-01-15T10:00:00Z") == datetime(
        2026, 1, 15, 12, 0, tzinfo=timezone.utc
    )


def test_an_iso_date_carrying_seconds_keeps_them():
    assert parse_date("2026-01-15T09:00:30") == datetime(
        2026, 1, 15, 14, 0, 30, tzinfo=timezone.utc
    )


def test_a_date_in_no_recognized_format_still_says_so():
    with pytest.raises(ValueError, match="Invalid date format"):
        parse_date("last tuesday")


# --- dates going out: history ------------------------------------------------

class FakeHistory:
    """Records the dates it was called with and serves no rows."""

    def __init__(self):
        self.calls = []

    def _record(self, from_date, to_date, group=None):
        self.calls.append((from_date, to_date))
        return []

    history_deals_get = _record
    history_orders_get = _record

    def last_error(self):
        return (0, "ok")


@pytest.fixture
def history(monkeypatch):
    fake = FakeHistory()
    monkeypatch.setattr(deals_source, "mt5", fake)
    monkeypatch.setattr(orders_source, "mt5", fake)
    return fake


def test_deals_read_a_bare_from_date_in_the_output_zone(history):
    get_deals(FakeConnection(), from_date="2026-01-15")
    assert history.calls[0][0] == datetime(2026, 1, 15, 5, 0, tzinfo=timezone.utc)


def test_orders_read_a_bare_from_date_in_the_output_zone(history):
    get_orders(FakeConnection(), from_date="2026-01-15")
    assert history.calls[0][0] == datetime(2026, 1, 15, 5, 0, tzinfo=timezone.utc)


def test_deals_read_a_bare_to_date_as_the_end_of_the_day(history):
    """A range ending '2026-01-15' that stops at midnight leaves the whole named
    day out of the results, which is never what the caller meant."""
    get_deals(FakeConnection(), to_date="2026-01-15")
    assert history.calls[0][1] == datetime(2026, 1, 16, 4, 59, tzinfo=timezone.utc)


def test_orders_read_a_bare_to_date_as_the_end_of_the_day(history):
    get_orders(FakeConnection(), to_date="2026-01-15")
    assert history.calls[0][1] == datetime(2026, 1, 16, 4, 59, tzinfo=timezone.utc)


def test_deals_accept_an_iso_date(history):
    """History and candles read their dates the same way or not at all."""
    get_deals(FakeConnection(), from_date="2026-01-15T09:00")
    assert history.calls[0][0] == datetime(2026, 1, 15, 14, 0, tzinfo=timezone.utc)


def test_orders_accept_an_iso_date(history):
    get_orders(FakeConnection(), from_date="2026-01-15T09:00")
    assert history.calls[0][0] == datetime(2026, 1, 15, 14, 0, tzinfo=timezone.utc)


def test_the_default_range_ends_at_the_servers_wall_clock(history):
    """Left as the machine's clock, 'now' lands hours off on a server that is
    not in the machine's zone."""
    get_deals(FakeConnection())
    _, to_date = history.calls[0]
    server_now = datetime.now(ZoneInfo(SERVER)).replace(tzinfo=None)
    assert abs((to_date.replace(tzinfo=None) - server_now).total_seconds()) < 60


def test_the_default_range_starts_thirty_days_earlier(history):
    get_deals(FakeConnection())
    from_date, to_date = history.calls[0]
    assert abs((to_date - from_date).days - 30) <= 1


# --- dates coming back -------------------------------------------------------

def test_candle_times_come_back_in_the_output_zone(monkeypatch):
    row = {
        "time": JANUARY_NOON, "open": 1.1, "high": 1.2, "low": 1.0,
        "close": 1.15, "tick_volume": 100, "spread": 1, "real_volume": 0,
    }

    class FakeMT5:
        def copy_rates_from_pos(self, symbol, tf, start, count):
            return [row]

    monkeypatch.setattr(latest_module, "mt5", FakeMT5())
    monkeypatch.setattr(common, "get_symbols", lambda connection, name: [name])
    monkeypatch.setattr(common.Timeframe, "get", staticmethod(lambda name: 3600))

    df = get_candles_latest(None, "EURUSD", "H1", count=1)
    assert df["time"].iloc[0] == pd.Timestamp("2026-01-15 07:00", tz=OUTPUT)


def test_deal_times_come_back_in_the_output_zone(monkeypatch):
    deal = {"ticket": 1, "time": JANUARY_NOON, "symbol": "EURUSD", "type": 0,
            "entry": 1, "position_id": 9, "volume": 0.1, "price": 1.1,
            "commission": 0.0, "swap": 0.0, "profit": 1.0, "comment": ""}
    monkeypatch.setattr(deals_frame, "get_deals", lambda *a, **k: [deal])

    df = get_deals_as_dataframe(None)
    assert df.index[0] == pd.Timestamp("2026-01-15 07:00", tz=OUTPUT)


def test_position_times_come_back_in_the_output_zone():
    """Positions used to be converted to whatever zone the machine running the
    server happened to be in, which no caller can predict."""
    Position = namedtuple(
        "Position",
        "ticket time symbol type volume price_open sl tp profit",
    )
    positions = [Position(1, JANUARY_NOON, "EURUSD", 0, 0.1, 1.1, 0.0, 0.0, 5.0)]

    df = convert_positions_to_dataframe(positions)
    assert df["time"].iloc[0] == pd.Timestamp("2026-01-15 07:00", tz=OUTPUT)


def test_symbol_price_time_comes_back_in_the_output_zone(monkeypatch):
    Tick = namedtuple("Tick", "time bid ask last volume")

    class FakeMT5:
        def symbol_select(self, name, enable):
            return True

        def symbol_info_tick(self, name):
            return Tick(JANUARY_NOON, 1.1, 1.2, 1.15, 10)

    monkeypatch.setattr(price_module, "mt5", FakeMT5())

    price = get_symbol_price(None, "EURUSD")
    assert price["time"] == datetime(2026, 1, 15, 10, 0, tzinfo=timezone.utc)
    assert price["time"].hour == 7


def test_order_times_come_back_in_the_output_zone(monkeypatch):
    order = {"ticket": 1, "time_setup": JANUARY_NOON, "time_done": JANUARY_NOON,
             "time_expiration": 0, "symbol": "EURUSD", "type": 0, "state": 4,
             "volume_initial": 0.1, "price_open": 1.1, "sl": 0.0, "tp": 0.0,
             "position_id": 9, "comment": ""}
    monkeypatch.setattr(orders_frame, "get_orders", lambda *a, **k: [order])

    df = get_orders_as_dataframe(None)
    assert df.index[0] == pd.Timestamp("2026-01-15 07:00", tz=OUTPUT)
    assert df["time_done"].iloc[0] == pd.Timestamp("2026-01-15 07:00", tz=OUTPUT)
