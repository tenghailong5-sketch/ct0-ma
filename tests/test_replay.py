import pandas as pd

from ct0_ma.config import ScanConfig
from ct0_ma.replay import run_historical_replay


class FakeHistoricalProvider:
    def __init__(self):
        self.calls = []

    def get_market_snapshot(self, tradedate, as_of):
        self.calls.append(("snapshot", tradedate, as_of))
        return pd.DataFrame({"symbol": ["110001", "110002"]})

    def get_minute_bars(self, symbol, tradedate, as_of=None):
        self.calls.append(("bars", symbol, tradedate, as_of))
        times = pd.date_range(f"{tradedate[:4]}-{tradedate[4:6]}-{tradedate[6:]} 09:30",
                              periods=35, freq="min")
        return pd.DataFrame({
            "time": times,
            "volume": [100] * 35,
            "amount": [100_000] * 35,
            "price": [100 + i * 0.02 for i in range(35)],
        })


def test_replay_uses_historical_universe_and_asof_for_each_symbol():
    provider = FakeHistoricalProvider()
    result = run_historical_replay(
        provider, ["20261127"], "10:00", ScanConfig(min_score=0), max_bonds=1
    )
    assert len(result) == 1
    assert result.iloc[0]["symbol"] == "110001"
    assert ("snapshot", "20261127", "10:00") in provider.calls
    assert ("bars", "110001", "20261127", "10:00") in provider.calls
    assert result.iloc[0]["scanned_symbols"] == 1
