import pandas as pd

from ct0_ma.scanner import is_current_trading_day


def test_accepts_minute_bars_from_requested_trading_day():
    frame = pd.DataFrame({
        "时间": pd.date_range("2026-11-27 09:30", periods=3, freq="min"),
        "成交量": [100, 120, 110],
        "成交额": [100000, 120000, 110000],
        "最新价": [100.0, 100.1, 100.2],
    })
    ok, reason = is_current_trading_day(frame, pd.Timestamp("2026-11-27").date())
    assert ok is True
    assert reason == ""


def test_rejects_previous_session_instead_of_scoring_it_as_live():
    frame = pd.DataFrame({
        "时间": pd.date_range("2026-11-26 09:30", periods=3, freq="min"),
        "成交量": [100, 120, 110],
        "成交额": [100000, 120000, 110000],
        "最新价": [100.0, 100.1, 100.2],
    })
    ok, reason = is_current_trading_day(frame, pd.Timestamp("2026-11-27").date())
    assert ok is False
    assert "分钟行情已过期" in reason


def test_rejects_empty_minute_bars():
    ok, reason = is_current_trading_day(pd.DataFrame(), pd.Timestamp("2026-11-27").date())
    assert ok is False
    assert "分钟行情为空" in reason
