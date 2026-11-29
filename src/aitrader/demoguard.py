"""Last line of the "never real money" rule: every signed Bybit request must go to the demo host.

`demo_trading` is hard-required in the config (`ftbase.bot_start`), which makes ccxt send private
requests to api-demo.bybit.com. This wraps the exchange client's `sign` so a private (signed)
request to any other host is refused before it leaves the process – whatever a future config,
library update or code path does. Public market data is not touched. Idea taken from ChatGPT's
unmerged branch `codex/verified-demo-research` (20.11.2026), reduced to the one check that matters."""

from __future__ import annotations

from urllib.parse import urlsplit

DEMO_PREFIX = "api-demo."


try:  # an exchange error to Freqtrade: the order is refused and logged, the bot keeps running
    from ccxt.base.errors import PermissionDenied as _Base
except ImportError:  # unit tests without ccxt
    _Base = Exception


class RealMoneyBlocked(_Base):
    """A signed request outside the Bybit demo host."""


def is_private(api) -> bool:
    return "private" in str(api).lower()


def check(url: str, api) -> None:
    host = urlsplit(url or "").netloc.lower()
    if is_private(api) and not host.startswith(DEMO_PREFIX):
        raise RealMoneyBlocked(f"signed Bybit request to {host or url!r} refused: only the demo host is allowed")


def guard(client) -> bool:
    """Wrap one ccxt client (sync or async) once. Returns True if it was wrapped now."""
    if client is None or getattr(client, "_aitrader_demo_guard", False) or not hasattr(client, "sign"):
        return False
    native = client.sign

    def sign(*args, **kwargs):  # exactly the client's own signature (ccxt versions differ)
        req = native(*args, **kwargs)
        api = args[1] if len(args) > 1 else kwargs.get("api", "public")
        check((req or {}).get("url", ""), api)
        return req

    client.sign = sign
    client._aitrader_demo_guard = True
    return True
