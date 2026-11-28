"""Exploratory one-session replay using the free AKShare minute endpoint.

The current spot universe is used as a proxy universe, so results are not
point-in-time-universe-clean and must not be presented as a validated backtest.
"""
from __future__ import annotations

import pandas as pd

from .config import ScanConfig
from .indicators import calculate_metrics, normalize_minute_frame


def summarize_ranked_returns(result: pd.DataFrame, top_n: int = 3) -> pd.DataFrame:
    """Compare score-ranked top-N signals with the remaining eligible signals.

    Each metric uses only non-null forward-return observations and reports its
    own sample count. Different as-of observations are not independent trades.
    """
    columns = ["as_of", "group", "horizon", "n", "mean_pct", "median_pct", "win_rate_pct"]
    if result.empty or not {"eligible", "score", "as_of"}.issubset(result.columns):
        return pd.DataFrame(columns=columns)

    signals = result[result["eligible"] == True].copy()
    if signals.empty:
        return pd.DataFrame(columns=columns)
    signals["rank"] = signals.groupby("as_of")["score"].rank(
        method="first", ascending=False
    )
    signals["group"] = signals["rank"].map(
        lambda rank: f"top_{top_n}" if rank <= top_n else "remaining"
    )

    rows = []
    for (as_of, group_name), group in signals.groupby(["as_of", "group"], sort=True):
        for horizon in ("return_15m_pct", "return_30m_pct", "return_60m_pct", "close_return_pct"):
            if horizon not in group:
                continue
            values = pd.to_numeric(group[horizon], errors="coerce").dropna()
            if values.empty:
                continue
            rows.append({
                "as_of": as_of,
                "group": group_name,
                "horizon": horizon,
                "n": int(len(values)),
                "mean_pct": round(float(values.mean()), 4),
                "median_pct": round(float(values.median()), 4),
                "win_rate_pct": round(float((values > 0).mean() * 100), 2),
            })
    return pd.DataFrame(rows, columns=columns)


def run_akshare_replay(provider, as_of_times: list[str], config: ScanConfig | None = None,
                       top_universe: int = 80) -> tuple[pd.DataFrame, str]:
    cfg = config or ScanConfig()
    if not as_of_times:
        raise ValueError("至少提供一个回放时点")
    if top_universe < 1:
        raise ValueError("top_universe必须大于0")

    universe = provider.get_universe().copy()
    required = {"symbol", "name", "trade", "amount"}
    missing = required - set(universe.columns)
    if missing:
        raise RuntimeError(f"实时列表缺少字段: {sorted(missing)}")
    universe["amount"] = pd.to_numeric(universe["amount"], errors="coerce")
    universe["trade"] = pd.to_numeric(universe["trade"], errors="coerce")
    universe = universe.dropna(subset=["amount", "trade"])
    universe = universe[(universe["trade"] > 0) & (universe["amount"] > 0)]
    universe = universe.sort_values("amount", ascending=False).head(top_universe)

    records: list[dict] = []
    replay_date = None
    for item in universe.itertuples(index=False):
        try:
            raw = provider.get_minute_bars(str(item.symbol))
            bars = normalize_minute_frame(raw)
            if bars.empty:
                continue
            this_date = str(bars["time"].max().date())
            if replay_date is None:
                replay_date = this_date
            day = bars[bars["time"].dt.strftime("%Y-%m-%d") == replay_date].reset_index(drop=True)
            if day.empty:
                continue

            for as_of in as_of_times:
                hhmm = as_of.replace(":", "")
                if len(hhmm) != 4 or not hhmm.isdigit():
                    raise ValueError(f"回放时点格式错误: {as_of}")
                cutoff = pd.Timestamp(f"{replay_date} {hhmm[:2]}:{hhmm[2:]}")
                past = day[day["time"] <= cutoff].copy()
                metrics = calculate_metrics(past, cfg)
                future = day[day["time"] > cutoff].copy()
                row = {
                    "tradedate": replay_date, "as_of": f"{hhmm[:2]}:{hhmm[2:]}",
                    "symbol": str(item.symbol).zfill(6), "name": str(item.name),
                    **metrics,
                }
                if not past.empty:
                    entry = float(past.iloc[-1]["price"])
                    row["entry_price"] = entry
                    for minutes in (15, 30, 60):
                        target_time = cutoff + pd.Timedelta(minutes=minutes)
                        target_bars = future[future["time"] >= target_time]
                        # Do not silently turn missing bars or lunch breaks into a
                        # longer holding period. Allow at most one minute of delay.
                        if not target_bars.empty and target_bars.iloc[0]["time"] <= target_time + pd.Timedelta(minutes=1):
                            target_price = float(target_bars.iloc[0]["price"])
                            row[f"return_{minutes}m_pct"] = round(
                                (target_price / entry - 1) * 100, 4
                            )
                        else:
                            row[f"return_{minutes}m_pct"] = None
                    if not future.empty:
                        row["close_return_pct"] = round(
                            (float(future.iloc[-1]["price"]) / entry - 1) * 100, 4
                        )
                        row["max_favorable_pct"] = round(
                            (float(future["price"].max()) / entry - 1) * 100, 4
                        )
                        row["max_adverse_pct"] = round(
                            (float(future["price"].min()) / entry - 1) * 100, 4
                        )
                records.append(row)
            provider.pause(cfg.request_pause_seconds)
        except Exception as exc:
            records.append({
                "tradedate": replay_date, "symbol": str(item.symbol).zfill(6),
                "name": str(item.name), "eligible": False,
                "reason": f"历史分钟数据获取/计算失败: {type(exc).__name__}: {exc}",
            })

    result = pd.DataFrame(records)
    if not result.empty and "score" in result.columns:
        result = result.sort_values(
            ["as_of", "eligible", "score"], ascending=[True, False, False],
            na_position="last"
        )
    return result, replay_date or ""
