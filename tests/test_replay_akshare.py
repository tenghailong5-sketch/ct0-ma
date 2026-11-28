import pandas as pd

from ct0_ma.config import ScanConfig
from ct0_ma.replay_akshare import run_akshare_replay


class FakeAkshareProvider:
    def get_universe(self):
        return pd.DataFrame({
            "symbol": ["110001"], "name": ["测试转债"],
            "trade": [110.0], "amount": [100_000_000],
        })

    def get_minute_bars(self, symbol):
        times = pd.date_range("2026-11-27 09:30", periods=331, freq="min")
        prices = [100 + i * 0.01 for i in range(331)]
        return pd.DataFrame({
            "时间": times, "成交量": [100] * 331,
            "成交额": [100_000] * 331, "最新价": prices,
        })

    @staticmethod
    def pause(seconds):
        return None


def test_free_replay_clips_features_and_reports_forward_returns():
    result, tradedate = run_akshare_replay(
        FakeAkshareProvider(), ["10:00", "10:30"],
        ScanConfig(min_score=0), top_universe=1,
    )
    assert tradedate == "2026-11-27"
    assert len(result) == 2
    first = result[result["as_of"] == "10:00"].iloc[0]
    assert first["entry_price"] == 100.30
    assert first["return_15m_pct"] is not None
    assert first["return_15m_pct"] > 0
