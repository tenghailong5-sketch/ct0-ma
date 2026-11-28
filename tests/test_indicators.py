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



def test_market_synchronization_without_relative_strength_is_rejected():
    frame = sample_frame(35)
    times = pd.to_datetime(frame["时间"])
    i = range(35)
    prices = [100 + 0.02 * n + 0.001 * n * n + 0.03 * __import__("math").sin(n) for n in i]
    frame["最新价"] = prices
    frame["收盘"] = prices
    benchmark = pd.DataFrame({"时间": times, "收盘": prices})
    result = calculate_metrics(frame, ScanConfig(min_score=0), benchmark_frame=benchmark)
    assert bool(result["market_benchmark_available"]) is True
    assert result["market_correlation"] >= 0.90
    assert result["relative_strength_pct"] <= 0.01
    assert result["eligible"] is False
    assert "高度同步" in result["reason"]


def test_high_short_term_volatility_is_hard_rejected():
    frame = sample_frame(35)
    prices = [100 + n * 0.5 + (1 if n % 2 else -1) * 1.5 for n in range(35)]
    frame["最新价"] = prices
    frame["收盘"] = prices
    benchmark = pd.DataFrame({
        "时间": pd.to_datetime(frame["时间"]),
        "收盘": [100 + n * 0.01 for n in range(35)],
    })
    result = calculate_metrics(frame, ScanConfig(min_score=0), benchmark_frame=benchmark)
    assert result["volatility_pct_per_sqrt_min"] > ScanConfig().hard_volatility_pct_per_sqrt_min
    assert result["eligible"] is False
    assert "波动过大" in result["reason"]


def test_five_minute_replay_scales_windows_to_elapsed_minutes():
    frame = sample_frame(8)
    frame["时间"] = pd.date_range("2026-01-01 09:30", periods=8, freq="5min")
    result = calculate_metrics(frame, ScanConfig(min_score=0))
    assert result["bar_interval_minutes"] == 5
    assert "观察窗口不足" not in result.get("reason", "")


def test_missing_benchmark_pass_is_explicitly_exploratory():
    cfg = ScanConfig(min_score=0, require_market_benchmark=False)
    result = calculate_metrics(sample_frame(), cfg)
    assert result["eligible"] is True
    assert "大盘独立性未验证" in result["reason"]
    assert "不作为完整买点" in result["signal"]
