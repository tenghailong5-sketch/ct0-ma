import pandas as pd
import pytest

from ct0_ma.data.meoz_provider import MeozProvider


def test_meoz_minute_bars_clip_after_asof(monkeypatch):
    provider = MeozProvider.__new__(MeozProvider)
    provider._query = lambda params: pd.DataFrame({
        "trademin": ["0959", "1000", "1001"],
        "close": [100.0, 101.0, 102.0],
    })
    result = provider.get_minute_bars("123196.SZ", "20261127", as_of="10:00")
    assert result["trademin"].tolist() == ["0959", "1000"]
    assert result["close"].tolist() == [100.0, 101.0]


def test_meoz_market_snapshot_requires_hhmm():
    provider = MeozProvider.__new__(MeozProvider)
    provider._query = lambda params: pd.DataFrame([params])
    with pytest.raises(ValueError):
        provider.get_market_snapshot("20261127", "10am")


def test_meoz_market_snapshot_requests_exact_minute():
    provider = MeozProvider.__new__(MeozProvider)
    captured = {}
    def fake_query(params):
        captured.update(params)
        return pd.DataFrame()
    provider._query = fake_query
    provider.get_market_snapshot("20261127", "10:00")
    assert captured == {"tradedate": "20261127", "trademin": "1000"}


def test_meoz_field_names_normalize_for_metrics():
    from ct0_ma.indicators import normalize_minute_frame

    raw = pd.DataFrame({
        "time": pd.date_range("2026-11-27 09:30", periods=35, freq="min"),
        "vol": [100] * 35,
        "amount": [100_000] * 35,
        "close": [100 + i * 0.02 for i in range(35)],
        "vwap": [100 + i * 0.01 for i in range(35)],
    })
    normalized = normalize_minute_frame(raw)
    assert len(normalized) == 35
    assert {"time", "volume", "amount", "price"}.issubset(normalized.columns)
    assert normalized["volume"].iloc[-1] == 100

def test_meoz_full_time_and_trademin_normalize_without_duplicate_time():
    from ct0_ma.indicators import normalize_minute_frame

    raw = pd.DataFrame({
        "time": pd.date_range("2026-11-27 09:30", periods=25, freq="min"),
        "trademin": [f"{930 + i:04d}" for i in range(25)],
        "vol": [100] * 25,
        "amount": [100_000] * 25,
        "close": [100 + i * 0.01 for i in range(25)],
    })
    normalized = normalize_minute_frame(raw)
    assert len(normalized) == 25
    assert normalized.columns.tolist().count("time") == 1
    assert normalized["time"].iloc[0] == pd.Timestamp("2026-11-27 09:30")


def test_meoz_trademin_only_becomes_sortable_time():
    from ct0_ma.indicators import normalize_minute_frame

    raw = pd.DataFrame({
        "trademin": ["0931", "0930"],
        "vol": [100, 100],
        "amount": [100_000, 100_000],
        "close": [100.1, 100.0],
    })
    normalized = normalize_minute_frame(raw)
    assert normalized["time"].dt.strftime("%H%M").tolist() == ["0930", "0931"]
