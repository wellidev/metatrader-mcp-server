"""Unit tests for the MCP presentation helpers."""

import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, "src")))

import pandas as pd
import pytest

from metatrader_client.timezones import OUTPUT_TIMEZONE_ENV
from metatrader_mcp.utils import candles_to_csv, frame_to_csv


def sample_frame():
    return pd.DataFrame({
        "symbol": ["EURUSD", "EURUSD"],
        "timeframe": ["H1", "M15"],
        "close": [1.16471, 1.16468],
    })


def candle_frame(**overrides):
    data = {
        "time": pd.to_datetime(["2026-08-13 14:00", "2026-08-13 13:00"], utc=True),
        "open": [1.16412, 1.16350],
        "close": [1.16471, 1.16412],
        "tick_volume": [4821, 5107],
        "spread": [1, 1],
        "real_volume": [0, 0],
    }
    data.update(overrides)
    return pd.DataFrame(data)


# --- frame_to_csv -----------------------------------------------------------

def test_frame_to_csv_omits_the_index_by_default():
    csv = frame_to_csv(sample_frame())
    assert csv.splitlines()[0] == "symbol,timeframe,close"
    assert csv.splitlines()[1] == "EURUSD,H1,1.16471"


def test_frame_to_csv_keeps_a_named_index_when_asked():
    df = sample_frame().set_index("symbol")
    csv = frame_to_csv(df, index=True)
    assert csv.splitlines()[0] == "symbol,timeframe,close"


def test_frame_to_csv_pins_the_line_terminator():
    assert frame_to_csv(pd.DataFrame({"close": [1.0]})) == "close\n1.0\n"


def test_frame_to_csv_passes_through_non_frames():
    assert frame_to_csv("already a string") == "already a string"


# --- candles_to_csv: compact time -------------------------------------------

def test_candles_to_csv_compacts_the_timestamp():
    csv = candles_to_csv(candle_frame())
    assert csv.splitlines()[1].startswith("2026-08-13T14:00,")
    assert "+00:00" not in csv


def test_candles_to_csv_leaves_a_non_datetime_time_column_alone():
    csv = candles_to_csv(candle_frame(time=["a", "b"]))
    assert csv.splitlines()[1].startswith("a,")


# --- candles_to_csv: when dropping the offset would lose information ---------
#
# The offset is dropped because it repeats. Across a daylight saving fall-back
# it stops repeating: two bars an hour apart both read '01:00', and naming the
# zone in the trailing block does not separate them - the zone is what has two
# offsets. There, the offset earns its bytes.

def fall_back_frame():
    """Two bars either side of the hour New York repeats on 2026-11-01."""
    times = pd.to_datetime(["2026-11-01 06:00", "2026-11-01 05:00"], utc=True)
    return candle_frame(time=times.tz_convert("America/New_York"))


def test_candles_to_csv_keeps_the_offset_when_the_frame_changes_offset():
    csv = candles_to_csv(fall_back_frame())
    assert "2026-11-01T01:00-0500" in csv
    assert "2026-11-01T01:00-0400" in csv


def test_candles_to_csv_still_drops_an_offset_that_holds_for_the_frame():
    times = pd.to_datetime(["2026-08-13 14:00", "2026-08-13 13:00"], utc=True)
    csv = candles_to_csv(candle_frame(time=times.tz_convert("America/New_York")))
    assert "2026-08-13T10:00," in csv
    assert "-0400" not in csv


# --- candles_to_csv: drop columns that carry no information -----------------

def test_candles_to_csv_drops_an_all_zero_column():
    csv = candles_to_csv(candle_frame())
    assert "real_volume" not in csv


def test_candles_to_csv_keeps_a_constant_non_zero_column():
    csv = candles_to_csv(candle_frame())
    assert "spread" in csv


def test_candles_to_csv_keeps_a_column_that_is_only_partly_zero():
    csv = candles_to_csv(candle_frame(real_volume=[0, 17]))
    assert "real_volume" in csv


def test_candles_to_csv_does_not_touch_price_columns_that_are_zero():
    csv = candles_to_csv(candle_frame(open=[0.0, 0.0]))
    assert "open" in csv


# --- candles_to_csv: trailing report blocks ---------------------------------

def test_candles_to_csv_without_reports_has_no_blocks():
    csv = candles_to_csv(candle_frame())
    assert "# errors" not in csv
    assert "# truncated" not in csv


def test_candles_to_csv_appends_the_errors_block():
    df = candle_frame()
    df.attrs["errors"] = [
        {"symbol": "XAUUSDX", "timeframe": "H1", "error": "Symbol 'XAUUSDX' not found"},
    ]
    csv = candles_to_csv(df)
    body, _, errors = csv.partition("\n\n# errors\n")
    assert errors == "symbol,timeframe,error\nXAUUSDX,H1,Symbol 'XAUUSDX' not found\n"
    assert "XAUUSDX" not in body


def test_candles_to_csv_appends_the_truncation_block():
    df = candle_frame()
    df.attrs["truncated"] = [
        {"symbol": "EURUSD", "timeframe": "H1", "returned": 100, "available": 744},
    ]
    csv = candles_to_csv(df)
    _, _, report = csv.partition("\n\n# truncated\n")
    assert report == "symbol,timeframe,returned,available\nEURUSD,H1,100,744\n"


def test_candles_to_csv_reports_truncation_before_errors():
    df = candle_frame()
    df.attrs["truncated"] = [{"symbol": "EURUSD", "timeframe": "H1", "returned": 1, "available": 9}]
    df.attrs["errors"] = [{"symbol": "XAUUSDX", "timeframe": "H1", "error": "nope"}]
    csv = candles_to_csv(df)
    assert csv.index("# truncated") < csv.index("# errors")


def test_candles_to_csv_accepts_a_frame_without_attrs():
    assert candles_to_csv(pd.DataFrame({"close": [1.0]})) == "close\n1.0\n"


def test_candles_to_csv_passes_through_non_frames():
    assert candles_to_csv("already a string") == "already a string"


# --- the timezone the timestamps are in -------------------------------------
#
# The compact format drops the offset to save a payload's worth of repetition,
# so the zone has to be stated somewhere. It goes in a trailing block, like the
# other things the caller should know about the data.

def test_candles_to_csv_names_the_timezone(monkeypatch):
    monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, "America/Sao_Paulo")
    assert candles_to_csv(candle_frame()).endswith("\n\n# timezone: America/Sao_Paulo\n")


def test_candles_to_csv_names_the_timezone_even_when_it_is_utc(monkeypatch):
    monkeypatch.delenv(OUTPUT_TIMEZONE_ENV, raising=False)
    assert "# timezone: UTC" in candles_to_csv(candle_frame())


def test_the_timezone_block_leaves_the_rows_where_they_were():
    csv = candles_to_csv(candle_frame())
    assert csv.splitlines()[1].startswith("2026-08-13T14:00,")


def test_the_timezone_is_named_before_the_other_blocks():
    df = candle_frame()
    df.attrs["errors"] = [{"symbol": "XAUUSDX", "timeframe": "H1", "error": "nope"}]
    csv = candles_to_csv(df)
    assert csv.index("# timezone") < csv.index("# errors")


def test_frame_to_csv_names_the_timezone_of_a_datetime_index(monkeypatch):
    monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, "America/Sao_Paulo")
    df = pd.DataFrame({"profit": [5.9]}, index=pd.to_datetime(["2026-08-13 14:00"], utc=True))
    df.index.name = "time"
    assert "# timezone: America/Sao_Paulo" in frame_to_csv(df, index=True)


def test_frame_to_csv_names_the_timezone_of_a_datetime_column(monkeypatch):
    monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, "America/Sao_Paulo")
    df = pd.DataFrame({"time": pd.to_datetime(["2026-08-13 14:00"], utc=True), "profit": [5.9]})
    assert "# timezone: America/Sao_Paulo" in frame_to_csv(df)


def test_a_frame_without_timestamps_says_nothing_about_timezones():
    assert "# timezone" not in frame_to_csv(sample_frame())


# --- output_path: the payload goes to disk, only an envelope comes back ------
#
# A year of M1 candles is megabytes of CSV, and a caller that only wants to run
# a backtest over them has no use for the rows in its context window. With an
# output_path the rows go to a file and the call returns what the caller
# actually has to know: where they landed, and what the data covers.

def test_output_path_writes_the_file(tmp_path):
    target = tmp_path / "candles.csv"
    candles_to_csv(candle_frame(), output_path=str(target))
    assert target.read_text().splitlines()[0].startswith("time,")


def test_output_path_returns_an_envelope_instead_of_the_rows(tmp_path):
    envelope = candles_to_csv(candle_frame(), output_path=str(tmp_path / "candles.csv"))
    assert isinstance(envelope, dict)
    assert "1.16471" not in str(envelope)


def test_the_envelope_names_the_absolute_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    envelope = candles_to_csv(candle_frame(), output_path="out/candles.csv")
    assert os.path.isabs(envelope["path"])
    assert os.path.exists(envelope["path"])


def test_the_envelope_counts_the_rows(tmp_path):
    envelope = candles_to_csv(candle_frame(), output_path=str(tmp_path / "c.csv"))
    assert envelope["rows"] == 2


def test_the_written_file_holds_only_the_csv(tmp_path):
    """The reports belong in the envelope; a file with '# errors' glued to the
    end of it is no longer a CSV any reader can open."""
    df = candle_frame()
    df.attrs["errors"] = [{"symbol": "XAUUSDX", "timeframe": "H1", "error": "nope"}]
    df.attrs["truncated"] = [{"symbol": "EURUSD", "timeframe": "H1", "returned": 2, "available": 9}]
    target = tmp_path / "c.csv"
    candles_to_csv(df, output_path=str(target))
    written = target.read_text()
    assert "#" not in written


def test_the_envelope_carries_the_errors(tmp_path):
    df = candle_frame()
    df.attrs["errors"] = [{"symbol": "XAUUSDX", "timeframe": "H1", "error": "nope"}]
    envelope = candles_to_csv(df, output_path=str(tmp_path / "c.csv"))
    assert envelope["errors"] == [{"symbol": "XAUUSDX", "timeframe": "H1", "error": "nope"}]


def test_the_envelope_carries_the_truncation_report(tmp_path):
    df = candle_frame()
    df.attrs["truncated"] = [{"symbol": "EURUSD", "timeframe": "H1", "returned": 2, "available": 9}]
    envelope = candles_to_csv(df, output_path=str(tmp_path / "c.csv"))
    assert envelope["truncated"] == [{"symbol": "EURUSD", "timeframe": "H1", "returned": 2, "available": 9}]


def test_the_envelope_reports_nothing_wrong_when_nothing_was(tmp_path):
    envelope = candles_to_csv(candle_frame(), output_path=str(tmp_path / "c.csv"))
    assert envelope["errors"] == []
    assert envelope["truncated"] == []


def test_the_envelope_names_the_timezone(tmp_path, monkeypatch):
    monkeypatch.setenv(OUTPUT_TIMEZONE_ENV, "America/Sao_Paulo")
    envelope = candles_to_csv(candle_frame(), output_path=str(tmp_path / "c.csv"))
    assert envelope["timezone"] == "America/Sao_Paulo"


def test_the_envelope_spans_the_time_column(tmp_path):
    envelope = candles_to_csv(candle_frame(), output_path=str(tmp_path / "c.csv"))
    assert envelope["first_time"].startswith("2026-08-13T13:00")
    assert envelope["last_time"].startswith("2026-08-13T14:00")


def test_the_envelope_spans_a_datetime_index(tmp_path):
    df = pd.DataFrame(
        {"profit": [5.9, 2.1]},
        index=pd.to_datetime(["2026-08-13 14:00", "2026-08-12 09:30"], utc=True),
    )
    df.index.name = "time"
    envelope = frame_to_csv(df, index=True, output_path=str(tmp_path / "deals.csv"))
    assert envelope["first_time"].startswith("2026-08-12T09:30")
    assert envelope["last_time"].startswith("2026-08-13T14:00")


def test_the_envelope_has_no_span_without_timestamps(tmp_path):
    envelope = frame_to_csv(sample_frame(), output_path=str(tmp_path / "f.csv"))
    assert envelope["first_time"] is None
    assert envelope["last_time"] is None


# --- output_path: which symbols the file covers ------------------------------
#
# combine() only adds a 'symbol' column when more than one symbol was asked
# for, so a single-symbol file has nothing in it naming its own symbol. The
# caller passes what it requested, and the column wins when there is one.

def test_the_envelope_lists_the_symbols_in_the_column(tmp_path):
    df = candle_frame(symbol=["GBPUSD", "EURUSD"])
    envelope = candles_to_csv(df, output_path=str(tmp_path / "c.csv"), symbols=["ignored"])
    assert envelope["symbols"] == ["GBPUSD", "EURUSD"]


def test_the_envelope_lists_each_symbol_once(tmp_path):
    df = candle_frame(symbol=["EURUSD", "EURUSD"])
    envelope = candles_to_csv(df, output_path=str(tmp_path / "c.csv"))
    assert envelope["symbols"] == ["EURUSD"]


def test_the_envelope_falls_back_to_the_requested_symbols(tmp_path):
    envelope = candles_to_csv(candle_frame(), output_path=str(tmp_path / "c.csv"), symbols="EURUSD")
    assert envelope["symbols"] == ["EURUSD"]


def test_the_envelope_accepts_a_list_of_requested_symbols(tmp_path):
    envelope = candles_to_csv(
        candle_frame(), output_path=str(tmp_path / "c.csv"), symbols=["EURUSD", "GBPUSD"]
    )
    assert envelope["symbols"] == ["EURUSD", "GBPUSD"]


def test_the_envelope_lists_no_symbols_when_nothing_names_one(tmp_path):
    envelope = candles_to_csv(candle_frame(), output_path=str(tmp_path / "c.csv"))
    assert envelope["symbols"] == []


# --- output_path: writing --------------------------------------------------

def test_writing_creates_the_missing_directories(tmp_path):
    target = tmp_path / "reports" / "august" / "c.csv"
    candles_to_csv(candle_frame(), output_path=str(target))
    assert target.exists()


def test_writing_overwrites_an_existing_file(tmp_path):
    target = tmp_path / "c.csv"
    target.write_text("stale contents that must not survive\n")
    candles_to_csv(candle_frame(), output_path=str(target))
    assert "stale" not in target.read_text()


def test_the_written_file_uses_one_line_terminator(tmp_path):
    """Written in binary terms, because Windows text mode turns \\n into \\r\\n."""
    target = tmp_path / "c.csv"
    candles_to_csv(candle_frame(), output_path=str(target))
    assert b"\r\n" not in target.read_bytes()


def test_the_written_candles_keep_the_compact_format(tmp_path):
    target = tmp_path / "c.csv"
    candles_to_csv(candle_frame(), output_path=str(target))
    written = target.read_text()
    assert "2026-08-13T14:00," in written
    assert "real_volume" not in written


def test_the_written_history_keeps_its_index(tmp_path):
    df = sample_frame().set_index("symbol")
    target = tmp_path / "f.csv"
    frame_to_csv(df, index=True, output_path=str(target))
    assert target.read_text().splitlines()[0] == "symbol,timeframe,close"


def test_an_empty_frame_still_writes_a_file(tmp_path):
    target = tmp_path / "c.csv"
    envelope = candles_to_csv(pd.DataFrame(), output_path=str(target))
    assert target.exists()
    assert envelope["rows"] == 0
    assert envelope["first_time"] is None


def test_a_non_frame_refuses_to_be_filed(tmp_path):
    """Without a frame there is nothing to describe, and an envelope reading
    'rows: 0, errors: []' over a file holding an error message is a lie the
    caller cannot see through."""
    target = tmp_path / "f.csv"
    with pytest.raises(TypeError, match="DataFrame"):
        frame_to_csv("Failed to retrieve deals", output_path=str(target))
    assert not target.exists()
