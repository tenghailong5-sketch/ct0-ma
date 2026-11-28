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
