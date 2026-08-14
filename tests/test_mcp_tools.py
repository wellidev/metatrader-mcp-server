"""Tests for the MCP tools that can spill their payload to a file.

The tools themselves are thin: they call the client and hand the frame to a
renderer. What is worth testing is the wiring - that output_path reaches the
renderer at all, and that the symbols the caller asked for reach the envelope
even when the frame has no column naming them.
"""

import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, "src")))

from types import SimpleNamespace

import pandas as pd
import pytest

import metatrader_mcp.server as server


def candle_frame():
    df = pd.DataFrame({
        "time": pd.to_datetime(["2026-08-13 14:00", "2026-08-13 13:00"], utc=True),
        "open": [1.16412, 1.16350],
        "close": [1.16471, 1.16412],
    })
    df.attrs["errors"] = []
    df.attrs["truncated"] = []
    return df


def history_frame():
    df = pd.DataFrame(
        {"symbol": ["EURUSD"], "profit": [5.9]},
        index=pd.to_datetime(["2026-08-13 14:00"], utc=True),
    )
    df.index.name = "time"
    return df


def context(**modules):
    """A Context stub carrying a client built from the given module fakes."""
    client = SimpleNamespace(**modules)
    return SimpleNamespace(
        request_context=SimpleNamespace(lifespan_context=SimpleNamespace(client=client))
    )


def market(**operations):
    return context(market=SimpleNamespace(**operations))


def history(**operations):
    return context(history=SimpleNamespace(**operations))


# --- without output_path, nothing changes -----------------------------------

def test_get_candles_latest_still_returns_csv():
    ctx = market(get_candles_latest=lambda **kwargs: candle_frame())
    assert server.get_candles_latest(ctx, "EURUSD", "H1").startswith("time,")


def test_get_deals_still_returns_csv():
    ctx = history(get_deals_as_dataframe=lambda **kwargs: history_frame())
    assert server.get_deals(ctx).startswith("time,")


# --- with output_path, the rows land on disk --------------------------------

def test_get_candles_latest_writes_to_the_output_path(tmp_path):
    target = tmp_path / "candles.csv"
    ctx = market(get_candles_latest=lambda **kwargs: candle_frame())
    envelope = server.get_candles_latest(ctx, "EURUSD", "H1", output_path=str(target))
    assert envelope["rows"] == 2
    assert target.read_text().startswith("time,")


def test_get_candles_by_date_writes_to_the_output_path(tmp_path):
    target = tmp_path / "candles.csv"
    ctx = market(get_candles_by_date=lambda **kwargs: candle_frame())
    envelope = server.get_candles_by_date(ctx, "EURUSD", "H1", output_path=str(target))
    assert envelope["rows"] == 2
    assert target.read_text().startswith("time,")


def test_get_deals_writes_to_the_output_path(tmp_path):
    target = tmp_path / "deals.csv"
    ctx = history(get_deals_as_dataframe=lambda **kwargs: history_frame())
    envelope = server.get_deals(ctx, output_path=str(target))
    assert envelope["rows"] == 1
    assert target.read_text().startswith("time,")


def test_get_orders_writes_to_the_output_path(tmp_path):
    target = tmp_path / "orders.csv"
    ctx = history(get_orders_as_dataframe=lambda **kwargs: history_frame())
    envelope = server.get_orders(ctx, output_path=str(target))
    assert envelope["rows"] == 1
    assert target.read_text().startswith("time,")


# --- the envelope knows what it is holding ----------------------------------

def test_the_candle_envelope_names_the_requested_symbol(tmp_path):
    """A single-symbol frame carries no 'symbol' column, so the request is the
    only thing that knows what is in the file."""
    ctx = market(get_candles_latest=lambda **kwargs: candle_frame())
    envelope = server.get_candles_latest(ctx, "EURUSD", "H1", output_path=str(tmp_path / "c.csv"))
    assert envelope["symbols"] == ["EURUSD"]


def test_the_candle_envelope_names_every_requested_symbol(tmp_path):
    ctx = market(get_candles_by_date=lambda **kwargs: candle_frame())
    envelope = server.get_candles_by_date(
        ctx, ["EURUSD", "GBPUSD"], "H1", output_path=str(tmp_path / "c.csv")
    )
    assert envelope["symbols"] == ["EURUSD", "GBPUSD"]


def test_the_deal_envelope_names_the_symbols_it_found(tmp_path):
    """History filters by a group pattern, not by symbol, so only the rows know."""
    ctx = history(get_deals_as_dataframe=lambda **kwargs: history_frame())
    envelope = server.get_deals(ctx, symbol="*USD*", output_path=str(tmp_path / "d.csv"))
    assert envelope["symbols"] == ["EURUSD"]


def test_a_failed_write_says_so(tmp_path):
    """A directory where the file should go: the caller has to hear about it
    rather than get an envelope pointing at nothing."""
    target = tmp_path / "taken"
    target.mkdir()
    ctx = market(get_candles_latest=lambda **kwargs: candle_frame())
    with pytest.raises(OSError):
        server.get_candles_latest(ctx, "EURUSD", "H1", output_path=str(target))
