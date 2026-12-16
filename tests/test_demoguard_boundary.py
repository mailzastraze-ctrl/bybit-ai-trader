"""Regression checks for the demo-only network boundary."""

import pytest

from aitrader.demoguard import RealMoneyBlocked, check, guard


@pytest.mark.parametrize("url", [
    "https://api-demo.bybit.com/v5/order/create",
    "https://api-demo.bybit.com:443/v5/order/create",
])
def test_demo_private_allowed(url):
    check(url, "private")


@pytest.mark.parametrize("url", [
    "https://api.bybit.com/v5/order/create",
    "https://api-demo.example.org/v5/order/create",
    "https://api-demo.bybit.com.example.org/v5/order/create",
    "https://api-demo.bybit.com@api.bybit.com/v5/order/create",
    "https://name:secret@api-demo.bybit.com/v5/order/create",
    "http://api-demo.bybit.com/v5/order/create",
    "https://api-demo.bybit.com:444/v5/order/create",
    "https://api-demo.bybit.com:bad/v5/order/create",
    "https://[broken",
    "",
])
def test_private_fail_closed(url):
    with pytest.raises(RealMoneyBlocked) as exc:
        check(url, ["v5", "private"])
    assert "secret" not in str(exc.value)


def test_public_data_is_unaffected():
    check("https://api.bybit.com/v5/market/kline", "public")


def test_wrap_once_and_block_native_signed_request():
    class Client:
        def sign(self, path, api="public"):
            return {"url": "https://api.bybit.com/" + path, "api": api}

    client = Client()
    assert guard(client)
    assert not guard(client)
    assert client.sign("v5/market/kline")["url"].endswith("kline")
    with pytest.raises(RealMoneyBlocked):
        client.sign("v5/order/create", "private")
