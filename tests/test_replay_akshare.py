import pandas as pd

from ct0_ma.config import ScanConfig
from ct0_ma.replay_akshare import run_akshare_replay, summarize_ranked_returns


class FakeAkshareProvider:
    def __init__(self, missing_target_minutes=False):
        self.missing_target_minutes = missing_target_minutes

    def get_universe(self):
        return pd.DataFrame({
            "symbol": ["110001"], "name": ["测试转债"],
            "trade": [110.0], "amount": [100_000_000],
        })

    def get_minute_bars(self, symbol):
        times = pd.date_range("2026-11-27 09:30", periods=331, freq="min")
        prices = [100 + i * 0.01 for i in range(331)]
        frame = pd.DataFrame({
            "时间": times, "成交量": [100] * 331,
            "成交额": [100_000] * 331, "最新价": prices,
        })
        if self.missing_target_minutes:
            frame = frame[~frame["时间"].isin(pd.to_datetime([
                "2026-11-27 10:15", "2026-11-27 10:16"
            ]))]
        return frame

    @staticmethod
    def pause(seconds):
        return None


def test_free_replay_uses_elapsed_clock_time_for_forward_returns():
    result, tradedate = run_akshare_replay(
        FakeAkshareProvider(), ["10:00"],
        ScanConfig(min_score=0), top_universe=1,
    )
    assert tradedate == "2026-11-27"
    first = result.iloc[0]
    assert first["entry_price"] == 100.30
    assert first["return_15m_pct"] == 0.1496


def test_free_replay_does_not_count_missing_minutes_as_elapsed_horizon():
    result, _ = run_akshare_replay(
        FakeAkshareProvider(missing_target_minutes=True), ["10:00"],
        ScanConfig(min_score=0), top_universe=1,
    )
    assert pd.isna(result.iloc[0]["return_15m_pct"])


def test_ranked_summary_uses_non_null_samples_and_compares_top_three():
    frame = pd.DataFrame([
        {"as_of": "10:00", "eligible": True, "score": 95, "return_15m_pct": 1.0},
        {"as_of": "10:00", "eligible": True, "score": 90, "return_15m_pct": 0.5},
        {"as_of": "10:00", "eligible": True, "score": 85, "return_15m_pct": 0.2},
        {"as_of": "10:00", "eligible": True, "score": 80, "return_15m_pct": None},
        {"as_of": "10:00", "eligible": True, "score": 75, "return_15m_pct": -0.1},
    ])
    summary = summarize_ranked_returns(frame)
    top = summary[(summary["group"] == "top_3") & (summary["horizon"] == "return_15m_pct")].iloc[0]
    rest = summary[(summary["group"] == "remaining") & (summary["horizon"] == "return_15m_pct")].iloc[0]
    assert top["n"] == 3
    assert top["mean_pct"] == 0.5667
    assert rest["n"] == 1
    assert rest["mean_pct"] == -0.1
