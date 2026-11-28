import time
import pandas as pd
import akshare as ak


def normalize_universe(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize AKShare's Chinese spot-list columns to stable internal names."""
    if frame is None or frame.empty:
        raise RuntimeError("AKShare实时可转债列表为空")
    aliases = {
        "代码": "symbol", "转债代码": "symbol", "证券代码": "symbol", "symbol": "symbol",
        "名称": "name", "转债名称": "name", "证券名称": "name", "name": "name",
        "最新价": "trade", "现价": "trade", "trade": "trade", "price": "trade",
        "成交额": "amount", "成交金额": "amount", "amount": "amount",
    }
    rename = {column: aliases[column] for column in frame.columns if column in aliases}
    if "symbol" not in frame.columns and "code" in frame.columns:
        rename["code"] = "symbol"
    df = frame.rename(columns=rename).copy().loc[:, lambda x: ~x.columns.duplicated()]
    required = {"symbol", "name", "trade", "amount"}
    missing = required - set(df.columns)
    if missing:
        raise RuntimeError(f"实时列表字段不符合预期，缺少: {sorted(missing)}；实际字段: {list(frame.columns)}")
    df["symbol"] = df["symbol"].astype(str).str.strip().str.zfill(6)
    df["name"] = df["name"].astype(str).str.strip()
    df["trade"] = pd.to_numeric(df["trade"], errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    normalized = df.dropna(subset=["trade", "amount"])
    normalized = normalized[(normalized["trade"] > 0) & (normalized["amount"] >= 0)].copy()
    if normalized.empty:
        raise RuntimeError("实时列表没有有效价格和成交额记录")
    return normalized


class AkshareProvider:
    """AKShare adapter with a second endpoint for the live universe snapshot.

    The fallback covers the snapshot only. Minute bars still come from the
    Eastmoney endpoint and are never fabricated or replaced with daily bars.
    """
    def get_universe(self):
        errors = []
        sources = (
            ("sina", lambda: ak.bond_cb_realtime_sina()),
            ("eastmoney", lambda: ak.bond_zh_hs_cov_spot()),
        )
        for source, fetch in sources:
            try:
                result = normalize_universe(fetch())
                result.attrs["data_source"] = source
                return result
            except Exception as exc:
                errors.append(f"{source}: {type(exc).__name__}: {exc}")
        raise RuntimeError("所有可转债实时列表来源均失败；" + " | ".join(errors))

    def get_minute_bars(self, symbol: str):
        return ak.bond_cb_hist_min_em(
            symbol=str(symbol).zfill(6), period="1", adjust="",
            start_date="1979-09-01 09:30:00", end_date="2222-01-01 15:00:00",
        )

    def get_replay_bars(self, symbol: str):
        return ak.bond_cb_hist_min_em(
            symbol=str(symbol).zfill(6), period="5", adjust="",
            start_date="1979-09-01 09:30:00", end_date="2222-01-01 15:00:00",
        )

    def get_market_benchmark_bars(self, period: str = "1"):
        """CSI 300 intraday benchmark; period 1 for live, 5 for replay."""
        return ak.index_zh_a_hist_min_em(
            symbol="000300", period=period,
            start_date="1979-09-01 09:30:00", end_date="2222-01-01 15:00:00",
        )

    @staticmethod
    def pause(seconds: float):
        time.sleep(seconds)
