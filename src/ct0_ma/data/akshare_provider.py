import time
import akshare as ak

class AkshareProvider:
    """AKShare adapter. Network errors are surfaced, never replaced by fake data."""
    def get_universe(self):
        df = ak.bond_zh_hs_cov_spot()
        if df is None or df.empty:
            raise RuntimeError("AKShare实时可转债列表为空")
        return df

    def get_minute_bars(self, symbol: str):
        return ak.bond_zh_hs_cov_min(
            symbol=symbol, period="1", adjust="",
            start_date="1979-09-01 09:30:00",
            end_date="2222-01-01 15:00:00",
        )

    @staticmethod
    def pause(seconds: float):
        time.sleep(seconds)
