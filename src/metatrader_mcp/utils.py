import os
from typing import Any, Optional, Union

import pandas as pd

from metatrader_client import client
from metatrader_client.timezones import output_timezone_name, validate_timezones


# Candle timestamps always land on a minute boundary, so the seconds repeat
# identically on every row and are dropped. The offset usually repeats too, and
# the trailing '# timezone' block names the zone it belongs to - but a frame
# spanning a daylight saving change carries two offsets, and there dropping it
# would leave two different instants reading the same.
CANDLE_TIME_FORMAT = "%Y-%m-%dT%H:%M"
CANDLE_TIME_FORMAT_WITH_OFFSET = "%Y-%m-%dT%H:%M%z"

# Volume and spread fields that some brokers never populate. A column of nothing
# but zeros carries no information, so it is dropped rather than repeated.
CANDLE_OPTIONAL_COLUMNS = ("real_volume", "spread")


def frame_to_csv(
	df: Any,
	index: bool = False,
	output_path: Optional[str] = None,
	symbols: Optional[Union[str, list]] = None,
) -> Union[str, dict]:
	"""Render a DataFrame as CSV for an MCP payload.

	Args:
		df: The DataFrame (anything else is stringified).
		index: Keep the index. Only worth it when the index carries data, as in
			the history frames where it holds the timestamp.
		output_path: Write the CSV here instead of returning it (default: None).
		symbols: Symbols the caller asked for, used only when the frame has no
			'symbol' column to name them.

	Returns:
		Union[str, dict]: The CSV, with the line terminator pinned so the payload
		does not become CRLF on Windows; or, with an output_path, the envelope
		describing the file that was written.
	"""
	if not isinstance(df, pd.DataFrame):
		return _deliver(str(df), None, output_path, symbols)
	return _deliver(df.to_csv(index=index, lineterminator="\n"), df, output_path, symbols)


def candles_to_csv(
	df: Any,
	output_path: Optional[str] = None,
	symbols: Optional[Union[str, list]] = None,
) -> Union[str, dict]:
	"""Render a candle DataFrame as CSV, appending any per-pair reports.

	The candle fetchers return what they could retrieve and record what they
	could not in ``df.attrs``: pairs that failed under 'errors', and pairs with
	more candles available than the limit allowed under 'truncated'. Those are
	appended after the data as separate, clearly marked CSV blocks so a single
	string carries all three.

	Args:
		df: DataFrame returned by a candle operation (anything else is stringified).
		output_path: Write the CSV here instead of returning it (default: None).
		symbols: Symbols the caller asked for. A single-symbol frame carries no
			'symbol' column, so nothing else names what the file holds.

	Returns:
		Union[str, dict]: The candles as CSV without the index, optionally
		followed by a '# truncated' block and an '# errors' block; or, with an
		output_path, the envelope describing the file that was written.
	"""
	if not isinstance(df, pd.DataFrame):
		return _deliver(str(df), None, output_path, symbols)

	compact = _compact(df)
	return _deliver(compact.to_csv(index=False, lineterminator="\n"), df, output_path, symbols)


def _deliver(csv: str, df: Optional["pd.DataFrame"], output_path: Optional[str], symbols) -> Union[str, dict]:
	"""Return the CSV, or write it out and return the envelope describing it.

	Without an output_path the caller gets the rows and the trailing report
	blocks, as it always has. With one, the rows go to the file and the caller
	gets only what it needs to find and interpret them - which is the point:
	a year of M1 candles has no business in a context window.
	"""
	if output_path is None:
		return csv if df is None else _with_reports(csv, df)
	if df is None:
		# Nothing to describe, and an envelope reading 'rows: 0, errors: []' over
		# a file holding whatever this was would be a lie the caller cannot see
		# through. Better to fail where the mistake is.
		raise TypeError(f"Expected a DataFrame to write to {output_path}, got: {csv}")
	return _envelope(_write(csv, output_path), df, symbols)


def _write(csv: str, output_path: str) -> str:
	"""Write the CSV, creating any missing parent directories. Returns the path.

	newline='' rather than the default: the CSV already ends its lines with
	'\\n', and text mode on Windows would turn every one of them into '\\r\\n'.
	"""
	path = os.path.abspath(os.path.expanduser(output_path))
	parent = os.path.dirname(path)
	if parent:
		os.makedirs(parent, exist_ok=True)
	with open(path, "w", encoding="utf-8", newline="") as handle:
		handle.write(csv)
	return path


def _envelope(path: str, df: "pd.DataFrame", symbols) -> dict:
	"""Describe the file that was just written.

	Everything the trailing blocks would have said, plus where the rows went and
	what they span, so the caller can decide whether to read the file at all.
	"""
	first_time, last_time = _span(df)
	return {
		"path": path,
		"rows": len(df),
		"symbols": _symbols(df, symbols),
		"first_time": first_time,
		"last_time": last_time,
		"timezone": output_timezone_name() if _has_timestamps(df) else None,
		"errors": list(df.attrs.get("errors") or []),
		"truncated": list(df.attrs.get("truncated") or []),
	}


def _span(df: "pd.DataFrame") -> tuple:
	"""The earliest and latest timestamp in the frame, as ISO strings."""
	series = _timestamps(df)
	if series is None or series.empty:
		return None, None
	return series.min().isoformat(), series.max().isoformat()


def _timestamps(df: "pd.DataFrame") -> Optional["pd.Series"]:
	"""The frame's timestamps: its index for history, its 'time' column for candles."""
	if pd.api.types.is_datetime64_any_dtype(df.index):
		return pd.Series(df.index)
	for column in df.columns:
		if pd.api.types.is_datetime64_any_dtype(df[column]):
			return df[column]
	return None


def _symbols(df: "pd.DataFrame", requested) -> list:
	"""Which symbols the file covers, each named once.

	The rows win when they name their symbol. They only do when more than one
	was asked for - ``combine`` drops the column otherwise - so a single-symbol
	file falls back to what the caller requested. History has no such request to
	fall back on: it filters by a group pattern, so only the rows know.
	"""
	if "symbol" in df.columns:
		return list(dict.fromkeys(df["symbol"].dropna().astype(str)))
	if requested is None:
		return []
	if isinstance(requested, str):
		return [requested]
	return [str(symbol) for symbol in requested]


def _compact(df: "pd.DataFrame") -> "pd.DataFrame":
	"""Drop what repeats on every row: the timestamp tail and all-zero columns."""
	if df.empty:
		return df

	view = df
	if "time" in view.columns and pd.api.types.is_datetime64_any_dtype(view["time"]):
		view = view.copy()
		view["time"] = view["time"].dt.strftime(_time_format(view["time"]))

	empty = [
		column
		for column in CANDLE_OPTIONAL_COLUMNS
		if column in view.columns and (view[column] == 0).all()
	]
	return view.drop(columns=empty) if empty else view


def _time_format(times: "pd.Series") -> str:
	"""Keep the offset only when the frame has more than one to keep.

	Across a daylight saving fall-back the zone name no longer identifies the
	offset - that is what having two of them means - so 01:00 before the change
	and 01:00 after render identically and cannot even be put back in order.
	"""
	if not isinstance(times.dtype, pd.DatetimeTZDtype):
		return CANDLE_TIME_FORMAT
	if times.dt.strftime("%z").nunique() > 1:
		return CANDLE_TIME_FORMAT_WITH_OFFSET
	return CANDLE_TIME_FORMAT


def _with_reports(csv: str, df: "pd.DataFrame") -> str:
	"""Append the trailing blocks that describe the data above them.

	First the timezone the timestamps are in, then what the operation could not
	deliver: rows dropped to a limit under 'truncated' and pairs that failed
	under 'errors', both recorded in ``df.attrs``. Each becomes its own marked
	block after a blank line, so one string carries the data and everything the
	caller should know about it.
	"""
	blocks = [csv]
	blocks.extend(_timezone_block(df))
	blocks.extend(_report(df.attrs.get("truncated"), "truncated"))
	blocks.extend(_report(df.attrs.get("errors"), "errors"))
	return "\n".join(blocks)


def _timezone_block(df: "pd.DataFrame") -> list:
	"""Name the zone the timestamps are in, when the frame has any.

	The compact candle format drops the offset because it repeats on every row,
	and a bare '2026-08-13T14:00' means nothing without knowing which clock it
	is on. The zone name rather than the offset: a range crossing a daylight
	saving change has two offsets but only ever one zone.
	"""
	if not _has_timestamps(df):
		return []
	return [f"# timezone: {output_timezone_name()}\n"]


def _has_timestamps(df: "pd.DataFrame") -> bool:
	"""Whether the frame carries a datetime anywhere the caller will read it."""
	if pd.api.types.is_datetime64_any_dtype(df.index):
		return True
	return any(pd.api.types.is_datetime64_any_dtype(df[column]) for column in df.columns)


def _report(rows: Any, name: str) -> list:
	"""Render a trailing '# <name>' CSV block, or nothing when there is no data."""
	if not rows:
		return []
	report_csv = pd.DataFrame(rows).to_csv(index=False, lineterminator="\n")
	return [f"# {name}\n{report_csv}"]


def resolve_transport_config(transport=None, host=None, port=None):
	"""Resolve transport config: CLI flag > env var > default."""
	transport = transport or os.getenv("MCP_TRANSPORT", "sse")
	host = host or os.getenv("MCP_HOST", "0.0.0.0")
	port = port if port is not None else int(os.getenv("MCP_PORT", "8080"))
	return transport, host, port


def run_mcp(mcp, transport, host, port):
	"""Run the MCP server with the resolved transport config."""
	if transport == "stdio":
		mcp.run(transport="stdio")
	else:
		mcp.settings.host = host
		mcp.settings.port = port
		# Disable DNS rebinding protection when binding to all interfaces,
		# since the server is intended to be accessed remotely.
		if host == "0.0.0.0":
			mcp.settings.transport_security.enable_dns_rebinding_protection = False
		mcp.run(transport=transport)

def init(
	login: Optional[Union[str, int]],
	password: Optional[str],
	server: Optional[str],
	path: Optional[str] = None,
) -> Optional[client.MT5Client]:
	"""
	Initialize MT5Client

	Args:
		login (Optional[Union[str, int]]): Login ID
		password (Optional[str]): Password
		server (Optional[str]): Server name
		path (Optional[str]): Path to MT5 terminal executable (default: None for auto-detect)

	Returns:
		Optional[client.MT5Client]: MT5Client instance if all parameters are provided, None otherwise

	Raises:
		ValueError: If MT5_TIMEZONE or MT5_SERVER_TIMEZONE names an unknown zone.
	"""

	# Checked before the connection is attempted: a typo here is cheap to find
	# now and expensive to find in a timestamp three days from now.
	validate_timezones()

	if login and password and server:
		config = {
			"login": int(login),
			"password": password,
			"server": server,
		}

		# Add path to config if provided
		if path:
			config["path"] = path

		mt5_client = client.MT5Client(config=config)
		mt5_client.connect()
		return mt5_client

	return None
	
def get_client(ctx: Any) -> Optional[client.MT5Client]:
	return ctx.request_context.lifespan_context.client