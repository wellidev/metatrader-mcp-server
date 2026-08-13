import click
import os
from typing import Optional
from dotenv import load_dotenv
from metatrader_mcp.server import mcp
from metatrader_mcp.utils import resolve_transport_config, run_mcp

CREDENTIAL_HELP = (
    "Pass --login, --password and --server, or set LOGIN, PASSWORD and SERVER "
    "in the environment or in a .env file next to where you run the server."
)


@click.command()
@click.option("--login", default=None, help="MT5 login ID (default: LOGIN in the environment or .env)")
@click.option("--password", default=None, help="MT5 password (default: PASSWORD in the environment or .env)")
@click.option("--server", default=None, help="MT5 server name (default: SERVER in the environment or .env)")
@click.option("--path", default=None, help="Path to MT5 terminal executable (optional, auto-detected if not provided)")
@click.option("--transport", default=None, type=click.Choice(["sse", "stdio", "streamable-http"], case_sensitive=False), help="MCP transport type (default: sse, env: MCP_TRANSPORT)")
@click.option("--host", default=None, help="Host to bind for SSE/HTTP transport (default: 0.0.0.0, env: MCP_HOST)")
@click.option("--port", default=None, type=int, help="Port to bind for SSE/HTTP transport (default: 8080, env: MCP_PORT)")
def main(login, password, server, path, transport, host, port):
    """Launch the MetaTrader MCP server.

    Credentials come from the flags when given, otherwise from the environment
    or a .env file. Keeping them out of the command line keeps them out of the
    process list and out of an MCP client's configuration file.
    """
    load_dotenv()

    login = _from_env(login, "LOGIN", "login")
    password = _from_env(password, "PASSWORD", "password")
    server = _from_env(server, "SERVER", "server")
    path = _from_env(path, "MT5_PATH", "mt5_path")

    missing = [
        name for name, value in (("login", login), ("password", password), ("server", server))
        if not value
    ]
    if missing:
        raise click.UsageError(
            f"Missing MT5 credentials: {', '.join(missing)}. {CREDENTIAL_HELP}"
        )

    # Fail here rather than deep inside the connection code, where int() would
    # raise something that says nothing about which value was wrong.
    if not str(login).strip().isdigit():
        raise click.UsageError(f"The MT5 login must be numeric, got '{login}'.")

    # The server module reads these back from the environment.
    os.environ["login"] = str(login)
    os.environ["password"] = password
    os.environ["server"] = server
    if path:
        os.environ["MT5_PATH"] = path

    transport, host, port = resolve_transport_config(transport, host, port)
    run_mcp(mcp, transport, host, port)


def _from_env(value: Optional[str], *names: str) -> Optional[str]:
    """Return the given value, or the first of `names` set in the environment.

    Both spellings are tried because the codebase reads the lowercase names
    while .env files conventionally use the uppercase ones. On Windows the
    distinction does not exist, but it does everywhere else.
    """
    if value:
        return value
    for name in names:
        found = os.getenv(name)
        if found:
            return found
    return None


if __name__ == "__main__":
    # pylint: disable=no-value-for-parameter
    main()
