"""Point-in-time historical scans using Meoz historical minute data."""
from __future__ import annotations

import pandas as pd

from .config import ScanConfig
from .indicators import calculate_metrics


def run_historical_replay(provider, dates: list[str], as_of: str,
                          config: ScanConfig | None = None,
                          max_bonds: int = 100) -> pd.DataFrame:
    """Scan historical snapshots without using bars later than as_of.

    Dates must be YYYYMMDD. The snapshot supplies the historical universe;
    each symbol's full intraday minute series is then clipped by the provider.
    """
    cfg = config or ScanConfig()
    if not dates:
        raise ValueError("至少提供一个历史交易日")
    if max_bonds < 0:
        raise ValueError("max_bonds不能小于0")

    records: list[dict] = []
    for tradedate in dates:
        snapshot = provider.get_market_snapshot(tradedate, as_of)
        if snapshot is None or snapshot.empty or "symbol" not in snapshot.columns:
            records.append({
                "tradedate": tradedate, "as_of": as_of, "eligible": False,
                "reason": "历史全市场快照为空或缺少symbol字段",
                "snapshot_rows": 0 if snapshot is None else len(snapshot),
            })
            continue

        symbols = snapshot["symbol"].dropna().astype(str).str.strip().str.upper()
        symbols = symbols[symbols != ""].drop_duplicates().tolist()
        total_symbols = len(symbols)
        if max_bonds:
            symbols = symbols[:max_bonds]
        truncated = len(snapshot) >= 6000

        for symbol in symbols:
            try:
                bars = provider.get_minute_bars(symbol, tradedate, as_of=as_of)
                metrics = calculate_metrics(bars, cfg)
                records.append({
                    "tradedate": tradedate, "as_of": as_of,
                    "symbol": symbol, "eligible": metrics.get("eligible", False),
                    **metrics,
                    "snapshot_symbols": total_symbols,
                    "scanned_symbols": len(symbols),
                    "snapshot_may_be_truncated": truncated,
                })
            except Exception as exc:
                records.append({
                    "tradedate": tradedate, "as_of": as_of, "symbol": symbol,
                    "eligible": False,
                    "reason": f"历史分钟数据获取/计算失败: {type(exc).__name__}: {exc}",
                    "snapshot_symbols": total_symbols,
                    "scanned_symbols": len(symbols),
                    "snapshot_may_be_truncated": truncated,
                })
    result = pd.DataFrame(records)
    if not result.empty and "score" in result.columns:
        result = result.sort_values(
            ["tradedate", "eligible", "score"],
            ascending=[True, False, False], na_position="last",
        )
    return result
