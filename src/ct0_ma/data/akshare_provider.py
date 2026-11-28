import time
import pandas as pd
import akshare as ak


def normalize_universe(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize AKShare's Chinese spot-list columns to stable internal names."""
    if frame is None or frame.empty:
        raise RuntimeError("AKShare实时可转债列表为空")

    aliases = {
        "代码": "symbol", "转债代码": "symbol", "证券代码": "symbol",
        "symbol": "symbol",
        "名称": "name", "转债名称": "name", "证券名称": "name",
        "name": "name",
        "最新价": "trade", "现价": "trade", "trade": "trade", "price": "trade",
        "成交额": "amount", "成交金额": "amount", "amount": "amount",
    }
    rename = {column: aliases[column] for column in frame.columns if column in aliases}
    if "symbol" not in frame.columns and "code" in frame.columns:
        rename["code"] = "symbol"
    df = frame.rename(columns=rename).copy()
    # Avoid duplicate canonical columns when source includes both symbol and code.
    df = df.loc[:, ~df.columns.duplicated()]
    required = {"symbol", "name", "trade", "amount"}
    missing = required - set(df.columns)
    if missing:
        raise RuntimeError(
            f"实时列表字段不符合预期，缺少: {sorted(missing)}；实际字段: {list(frame.columns)}"
        )

    # Keep exchange codes as six-character strings; never convert them to integers.
    df["symbol"] = df["symbol"].astype(str).str.strip().str.zfill(6)
    df["name"] = df["name"].astype(str).str.strip()
    df["trade"] = pd.to_numeric(df["trade"], errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    return df


class AkshareProvider:
    """AKShare adapter. Network errors are surfaced, never replaced by fake data."""

    def get_universe(self):
        return normalize_universe(ak.bond_cb_realtime_sina())

    def get_minute_bars(self, symbol: str):
        return ak.bond_cb_hist_min_em(
            symbol=str(symbol).zfill(6), period="1", adjust="",
            start_date="1979-09-01 09:30:00",
            end_date="2222-01-01 15:00:00",
        )


    def get_replay_bars(self, symbol: str):
        """Recent multi-session 5-minute bars for historical replay.

        AKShare's convertible-bond 1-minute endpoint only exposes the latest
        trading session; 5-minute bars are used only for replay, not live scans.
        """
        return ak.bond_cb_hist_min_em(
            symbol=str(symbol).zfill(6), period="5", adjust="",
            start_date="1979-09-01 09:30:00",
            end_date="2222-01-01 15:00:00",
        )

    @staticmethod
    def pause(seconds: float):
        time.sleep(seconds)
