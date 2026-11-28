import os
import time
import pandas as pd
import akshare as ak


def normalize_universe(frame: pd.DataFrame, source: str = "sina") -> pd.DataFrame:
    """Normalize live convertible-bond snapshots and preserve source semantics."""
    if frame is None or frame.empty:
        raise RuntimeError("实时可转债列表为空")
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
    # Jisilu reports turnover in 万元; internal convention is 元.
    if source == "jisilu":
        df["amount"] = df["amount"] * 10_000
    normalized = df.dropna(subset=["trade", "amount"])
    normalized = normalized[(normalized["trade"] > 0) & (normalized["amount"] >= 0)].copy()
    if normalized.empty:
        raise RuntimeError("实时列表没有有效价格和成交额记录")
    return normalized


class AkshareProvider:
    """Live snapshots use Sina first, with Jisilu as a clearly-labelled fallback.

    Without JISILU_COOKIE, Jisilu only returns its first 30 rows. That partial
    snapshot is never labelled as a complete market universe. Minute bars
    remain on the Eastmoney endpoint; no daily bars or synthetic values are
    substituted for minute data.
    """
    def get_universe(self):
        errors = []
        try:
            result = normalize_universe(ak.bond_cb_realtime_sina(), source="sina")
            result.attrs["data_source"] = "sina"
            result.attrs["universe_complete"] = True
            return result
        except Exception as exc:
            errors.append(f"sina: {type(exc).__name__}: {exc}")

        cookie = os.getenv("JISILU_COOKIE", "")
        try:
            raw = ak.bond_cb_jsl(cookie=cookie)
            result = normalize_universe(raw, source="jisilu")
            result.attrs["data_source"] = "jisilu"
            result.attrs["universe_complete"] = bool(cookie) or len(result) > 30
            result.attrs["universe_warning"] = (
                "" if result.attrs["universe_complete"]
                else "集思录未配置Cookie，仅返回前30只；本次不是全市场扫描"
            )
            return result
        except Exception as exc:
            errors.append(f"jisilu: {type(exc).__name__}: {exc}")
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
