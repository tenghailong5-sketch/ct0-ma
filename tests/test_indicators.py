import pandas as pd
from ct0_ma.config import ScanConfig
from ct0_ma.indicators import normalize_minute_frame, calc_vwap, calculate_metrics

def sample_frame(n=35):
    times = pd.date_range("2026-01-01 09:30", periods=n, freq="min")
    prices = [100 + i * 0.025 for i in range(n)]
    volumes = [100] * n
    # amount is in CNY; volume is lots (10 bonds per lot)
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
