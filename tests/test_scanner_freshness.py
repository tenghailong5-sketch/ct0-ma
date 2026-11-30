import pandas as pd

from ct0_ma.scanner import is_current_trading_day, is_fresh_intraday


def sample_frame(start):
    return pd.DataFrame({
        "时间": pd.date_range(start, periods=3, freq="min"),
        "成交量": [100, 120, 110],
        "成交额": [100000, 120000, 110000],
        "最新价": [100.0, 100.1, 100.2],
    })


def test_accepts_minute_bars_from_requested_trading_day():
    ok, reason = is_current_trading_day(sample_frame("2026-11-27 09:30"), pd.Timestamp("2026-11-27").date())
    assert ok is True
    assert reason == ""


def test_rejects_previous_session_instead_of_scoring_it_as_live():
    ok, reason = is_current_trading_day(sample_frame("2026-11-26 09:30"), pd.Timestamp("2026-11-27").date())
    assert ok is False
    assert "分钟行情已过期" in reason


def test_rejects_empty_minute_bars():
    ok, reason = is_current_trading_day(pd.DataFrame(), pd.Timestamp("2026-11-27").date())
    assert ok is False
    assert "分钟行情为空" in reason


def test_rejects_same_day_but_stale_minute_bars():
    frame = sample_frame("2026-11-27 09:30")
    ok, reason, stamp = is_fresh_intraday(frame, pd.Timestamp("2026-11-27 10:00").to_pydatetime())
    assert ok is False
    assert "不够新" in reason
    assert stamp == "2026-11-27 09:32:00"


def test_accepts_fresh_minute_bars():
    frame = sample_frame("2026-11-27 09:57")
    ok, reason, stamp = is_fresh_intraday(frame, pd.Timestamp("2026-11-27 10:00").to_pydatetime())
    assert ok is True
    assert reason == ""
    assert stamp == "2026-11-27 09:59:00"


def test_rejects_future_dated_minute_bars():
    frame = sample_frame("2026-11-27 10:01")
    ok, reason, _ = is_fresh_intraday(frame, pd.Timestamp("2026-11-27 10:00").to_pydatetime())
    assert ok is False
    assert "时间超前" in reason
