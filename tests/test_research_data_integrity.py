"""Regression tests for research transport and cache integrity."""

import json
from types import SimpleNamespace

import pytest
import requests

from aitrader.research import universe as U


def _relay(monkeypatch, payload):
    relay = object.__new__(U.Relay)
    relay.base, relay.token = "https://relay.invalid/", "test-token"
    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: payload)
    monkeypatch.setattr(requests, "get", lambda *a, **kw: response)
    return relay


@pytest.mark.parametrize("payload", [
    None, [], {}, {"result": {"list": []}}, {"retCode": 0},
    {"retCode": 0, "result": []}, {"retCode": 0, "result": None},
])
def test_malformed_exchange_envelope_is_not_empty_market_data(monkeypatch, payload):
    with pytest.raises(RuntimeError):
        _relay(monkeypatch, payload).get("/v5/market/kline", {})


def test_valid_empty_exchange_result_remains_valid(monkeypatch):
    relay = _relay(monkeypatch, {"retCode": 0, "result": {"list": []}})
    assert relay.get("/v5/market/kline", {}) == {"list": []}


def test_atomic_series_failure_keeps_previous_record(tmp_path, monkeypatch):
    path = tmp_path / "series.json"
    U._write_series(path, {"t": [1], "c": [10]})

    def interrupted(*args):
        raise OSError("simulated interrupted publish")

    monkeypatch.setattr(U.os, "replace", interrupted)
    with pytest.raises(OSError):
        U._write_series(path, {"t": [2], "c": [20]})
    assert json.loads(path.read_text()) == {"t": [1], "c": [10]}
    assert list(tmp_path.iterdir()) == [path]


def test_invalid_numeric_data_does_not_replace_valid_cache(tmp_path):
    path = tmp_path / "series.json"
    U._write_series(path, {"r": [0.001]})
    with pytest.raises(ValueError):
        U._write_series(path, {"r": [float("nan")]})
    assert json.loads(path.read_text()) == {"r": [0.001]}
    assert list(tmp_path.iterdir()) == [path]
