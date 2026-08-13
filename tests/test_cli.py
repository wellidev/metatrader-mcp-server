"""Tests for how the CLI resolves credentials.

The three credentials used to be required click options, so the load_dotenv()
call in main() could never actually supply them. They are optional now: a flag
wins, otherwise the environment (or a .env) does, and a clear error names what
is missing.
"""

import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, "src")))

import pytest
from click.testing import CliRunner

import metatrader_mcp.cli as cli_module
from metatrader_mcp.cli import main

CREDENTIAL_VARS = ("LOGIN", "PASSWORD", "SERVER", "login", "password", "server", "MT5_PATH")


@pytest.fixture
def launched(monkeypatch):
    """Capture what the CLI would have launched, without starting a server."""
    captured = {}

    def fake_run(mcp, transport, host, port):
        captured["transport"] = transport
        captured["host"] = host
        captured["port"] = port
        captured["env"] = {
            key: os.environ.get(key) for key in ("login", "password", "server", "MT5_PATH")
        }

    monkeypatch.setattr(cli_module, "run_mcp", fake_run)
    # A .env on the developer's machine must not leak into these tests.
    monkeypatch.setattr(cli_module, "load_dotenv", lambda: None)
    for name in CREDENTIAL_VARS:
        monkeypatch.delenv(name, raising=False)
    return captured


def run(args=()):
    return CliRunner().invoke(main, list(args))


# --- flags still work -------------------------------------------------------

def test_flags_supply_the_credentials(launched):
    result = run(["--login", "12345678", "--password", "secret", "--server", "MetaQuotes-Demo"])
    assert result.exit_code == 0, result.output
    assert launched["env"]["login"] == "12345678"
    assert launched["env"]["password"] == "secret"
    assert launched["env"]["server"] == "MetaQuotes-Demo"


def test_the_optional_path_is_forwarded(launched):
    run(["--login", "1", "--password", "p", "--server", "s", "--path", "C:/mt5/terminal64.exe"])
    assert launched["env"]["MT5_PATH"] == "C:/mt5/terminal64.exe"


# --- the environment fills the gaps -----------------------------------------

def test_uppercase_environment_variables_are_used(launched, monkeypatch):
    monkeypatch.setenv("LOGIN", "87654321")
    monkeypatch.setenv("PASSWORD", "from-env")
    monkeypatch.setenv("SERVER", "Broker-Live")

    result = run()
    assert result.exit_code == 0, result.output
    assert launched["env"]["login"] == "87654321"
    assert launched["env"]["password"] == "from-env"
    assert launched["env"]["server"] == "Broker-Live"


def test_lowercase_environment_variables_are_used(launched, monkeypatch):
    """The server module reads the lowercase names, so both spellings are accepted."""
    monkeypatch.setenv("login", "11112222")
    monkeypatch.setenv("password", "lower")
    monkeypatch.setenv("server", "Broker-Demo")

    result = run()
    assert result.exit_code == 0, result.output
    assert launched["env"]["login"] == "11112222"


def test_a_flag_beats_the_environment(launched, monkeypatch):
    monkeypatch.setenv("LOGIN", "00000000")
    monkeypatch.setenv("PASSWORD", "from-env")
    monkeypatch.setenv("SERVER", "from-env")

    run(["--login", "99999999"])
    assert launched["env"]["login"] == "99999999"
    assert launched["env"]["password"] == "from-env"


# --- missing credentials fail clearly ---------------------------------------

def test_nothing_supplied_names_all_three(launched):
    result = run()
    assert result.exit_code != 0
    assert "login" in result.output
    assert "password" in result.output
    assert "server" in result.output


def test_the_error_names_only_what_is_missing(launched, monkeypatch):
    monkeypatch.setenv("LOGIN", "12345678")
    monkeypatch.setenv("SERVER", "Broker-Demo")

    result = run()
    assert result.exit_code != 0
    assert "password" in result.output
    assert "MetaQuotes" not in result.output


def test_the_error_points_at_the_env_file(launched):
    result = run()
    assert ".env" in result.output


def test_a_non_numeric_login_is_rejected_early(launched, monkeypatch):
    monkeypatch.setenv("LOGIN", "not-a-number")
    monkeypatch.setenv("PASSWORD", "p")
    monkeypatch.setenv("SERVER", "s")

    result = run()
    assert result.exit_code != 0
    assert "login" in result.output.lower()


# --- transport resolution ---------------------------------------------------

def test_the_transport_defaults_to_sse(launched, monkeypatch):
    monkeypatch.delenv("MCP_TRANSPORT", raising=False)
    run(["--login", "1", "--password", "p", "--server", "s"])
    assert launched["transport"] == "sse"


def test_the_environment_can_select_stdio(launched, monkeypatch):
    """This is how the packaged console script is pointed at stdio, via .env."""
    monkeypatch.setenv("MCP_TRANSPORT", "stdio")
    run(["--login", "1", "--password", "p", "--server", "s"])
    assert launched["transport"] == "stdio"


def test_the_flag_beats_the_environment_for_transport(launched, monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "sse")
    run(["--login", "1", "--password", "p", "--server", "s", "--transport", "stdio"])
    assert launched["transport"] == "stdio"
