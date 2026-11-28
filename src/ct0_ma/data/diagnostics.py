from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd


def _latest_bar_time(frame: pd.DataFrame, timezone: str = "Asia/Shanghai"):
    if frame is None or frame.empty:
        return None
    aliases = {
        "时间": "time", "日期": "time", "datetime": "time",
        "trade_time": "time", "成交时间": "time", "时间戳": "time",
        "date": "time", "timestamp": "time",
    }
    df = frame.rename(columns={k: v for k, v in aliases.items() if k in frame.columns})
    if "time" not in df.columns:
        return None
    parsed = []
    for value in df["time"]:
        try:
            stamp = pd.Timestamp(value)
            if pd.isna(stamp):
                continue
            if stamp.tzinfo is None:
                stamp = stamp.tz_localize(timezone)
            else:
                stamp = stamp.tz_convert(timezone)
            parsed.append(stamp)
        except (TypeError, ValueError, OverflowError):
            continue
    return max(parsed) if parsed else None


def diagnose_provider(provider, sample_size: int = 5, now=None) -> dict:
    """Probe live snapshot and a few minute feeds; report facts, never synthesize data."""
    if sample_size < 1:
        raise ValueError("sample_size必须大于0")
    now = now or datetime.now(ZoneInfo("Asia/Shanghai"))
    now = pd.Timestamp(now)
    if now.tzinfo is None:
        now = now.tz_localize("Asia/Shanghai")
    else:
        now = now.tz_convert("Asia/Shanghai")
    fetched_at = now.isoformat()
    raw = provider.get_universe()
    universe = raw.copy()
    required = {"symbol", "name", "trade", "amount"}
    missing = sorted(required - set(universe.columns))
    if missing:
        raise RuntimeError(f"快照缺少标准字段: {missing}; 实际字段: {list(universe.columns)}")
    universe["amount"] = pd.to_numeric(universe["amount"], errors="coerce")
    universe["trade"] = pd.to_numeric(universe["trade"], errors="coerce")
    valid = universe.dropna(subset=["amount", "trade"]).sort_values("amount", ascending=False)
    selected = valid.head(sample_size)

    rows = []
    for item in selected.itertuples(index=False):
        symbol = str(item.symbol).zfill(6)
        row = {
            "symbol": symbol,
            "name": str(item.name),
            "snapshot_price": float(item.trade),
            "snapshot_amount": float(item.amount),
        }
        try:
            bars = provider.get_minute_bars(symbol)
            latest = _latest_bar_time(bars)
            row["minute_rows"] = 0 if bars is None else len(bars)
            row["minute_columns"] = [] if bars is None else list(bars.columns)
            row["latest_bar_time"] = None if latest is None else str(latest)
            row["latest_bar_date"] = None if latest is None else str(latest.date())
            row["fresh_for_today"] = bool(latest is not None and latest.date() == now.date())
            row["minute_status"] = (
                "当日分钟数据" if row["fresh_for_today"] else
                "无有效时间字段/无分钟数据" if latest is None else "非当日分钟数据（仅最近交易日历史行情）"
            )
        except Exception as exc:
            row["minute_error"] = f"{type(exc).__name__}: {exc}"
            row["minute_status"] = "接口调用失败"
        rows.append(row)

    return {
        "fetched_at": fetched_at,
        "market_date": str(now.date()),
        "snapshot_rows": int(len(universe)),
        "snapshot_source": raw.attrs.get("data_source", "unknown"),
        "snapshot_universe_complete": bool(raw.attrs.get("universe_complete", True)),
        "snapshot_warning": raw.attrs.get("universe_warning", ""),
        "snapshot_columns": list(raw.columns),
        "snapshot_valid_price_amount_rows": int(len(valid)),
        "snapshot_missing_price_ratio": float(universe["trade"].isna().mean()) if len(universe) else None,
        "snapshot_missing_amount_ratio": float(universe["amount"].isna().mean()) if len(universe) else None,
        "minute_probes": rows,
    }
