import pandas as pd
import pytest
from ct0_ma.config import ScanConfig
from ct0_ma.data.akshare_provider import normalize_universe
from ct0_ma.indicators import normalize_minute_frame, calc_vwap, calculate_metrics


def sample_frame(n=35):
    times = pd.date_range("2026-01-01 09:30", periods=n, freq="min")
    prices = [100 + i * 0.025 for i in range(n)]
    volumes = [100] * n
    amounts = [p * v * 10 for p, v in zip(prices, volumes)]
    return pd.DataFrame({"时间": times, "成交量": volumes, "成交额": amounts,
                         "最新价": prices, "收盘": prices})


def test_normalize_and_vwap():
    df = normalize_minute_frame(sample_frame())
    assert len(df) == 35
    vwap = calc_vwap(df)
    assert vwap.notna().all()
    assert 99 < vwap.iloc[-1] < 102


def test_metrics_returns_structured_result():
    result = calculate_metrics(sample_frame(), ScanConfig(min_score=0))
    assert "eligible" in result
    assert "score" in result
    assert result["vwap_slope_pct_per_min"] > 0


def test_normalize_chinese_spot_columns_and_keep_code_string():
    raw = pd.DataFrame({
        "代码": [123456, 110001],
        "名称": ["测试转债A", "测试转债B"],
        "最新价": [120.1, 108.2],
        "成交额": [30_000_000, 25_000_000],
    })
    normalized = normalize_universe(raw)
    assert normalized["symbol"].tolist() == ["123456", "110001"]
    assert normalized["trade"].tolist() == [120.1, 108.2]
    assert normalized["amount"].tolist() == [30_000_000, 25_000_000]


def test_universe_missing_required_columns_fails_loudly():
    with pytest.raises(RuntimeError, match="实际字段"):
        normalize_universe(pd.DataFrame({"代码": ["110001"], "名称": ["测试"]}))
