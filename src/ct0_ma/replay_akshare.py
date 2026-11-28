"""Exploratory multi-session replay using real AKShare 5-minute bars."""
from __future__ import annotations

from dataclasses import replace
import pandas as pd

from .config import ScanConfig
from .indicators import calculate_metrics, normalize_minute_frame, normalize_benchmark_frame


def summarize_ranked_returns(result: pd.DataFrame, top_n: int = 3) -> pd.DataFrame:
    columns = ["as_of", "group", "horizon", "n", "mean_pct", "median_pct", "win_rate_pct"]
    if result.empty or not {"eligible", "score", "as_of"}.issubset(result.columns):
        return pd.DataFrame(columns=columns)
    signals = result[result["eligible"] == True].copy()
    if signals.empty:
        return pd.DataFrame(columns=columns)
    rank_groups = ["tradedate", "as_of"] if "tradedate" in signals.columns else ["as_of"]
    signals["rank"] = signals.groupby(rank_groups)["score"].rank(method="first", ascending=False)
    signals["group"] = signals["rank"].map(lambda rank: f"top_{top_n}" if rank <= top_n else "remaining")
    rows = []
    group_columns = rank_groups + ["group"]
    for group_key, group in signals.groupby(group_columns, sort=True):
        if isinstance(group_key, tuple):
            key_values = dict(zip(group_columns, group_key))
        else:
            key_values = {group_columns[0]: group_key}
        date = key_values.get("tradedate")
        as_of = key_values["as_of"]
        group_name = key_values["group"]
        for horizon in ("return_15m_pct", "return_30m_pct", "return_60m_pct", "close_return_pct"):
            if horizon not in group: continue
            values = pd.to_numeric(group[horizon], errors="coerce").dropna()
            if values.empty: continue
            row = {"as_of": as_of, "group": group_name, "horizon": horizon,
                "n": int(len(values)), "mean_pct": round(float(values.mean()), 4),
                "median_pct": round(float(values.median()), 4),
                "win_rate_pct": round(float((values > 0).mean() * 100), 2)}
            if date is not None: row["tradedate"] = date
            rows.append(row)
    return pd.DataFrame(rows)


def run_akshare_replay(provider, as_of_times: list[str], config: ScanConfig | None = None,
                       top_universe: int = 80, days: int = 5) -> tuple[pd.DataFrame, str]:
    cfg = config or ScanConfig()
    # Historical index-minute coverage is shorter/inconsistent across free feeds.
    # Do not silently discard every historical bond signal when the index series
    # is unavailable; keep benchmark fields missing and evaluate bond-only setup.
    # Live scanner retains require_market_benchmark=True.
    replay_cfg = replace(cfg, require_market_benchmark=False)
    if not as_of_times: raise ValueError("至少提供一个回放时点")
    if top_universe < 1 or days < 1: raise ValueError("top_universe和days必须大于0")
    universe = provider.get_universe().copy()
    required = {"symbol", "name", "trade", "amount"}
    missing = required - set(universe.columns)
    if missing: raise RuntimeError(f"实时列表缺少字段: {sorted(missing)}")
    universe["amount"] = pd.to_numeric(universe["amount"], errors="coerce")
    universe["trade"] = pd.to_numeric(universe["trade"], errors="coerce")
    universe = universe.dropna(subset=["amount", "trade"])
    universe = universe[(universe["trade"] > 0) & (universe["amount"] > 0)].sort_values("amount", ascending=False).head(top_universe)
    cached, available_dates, records = [], set(), []
    for item in universe.itertuples(index=False):
        try:
            fetch_bars = getattr(provider, "get_replay_bars", provider.get_minute_bars)
            bars = normalize_minute_frame(fetch_bars(str(item.symbol)))
            if bars.empty:
                records.append({"tradedate": "", "as_of": "", "symbol": str(item.symbol).zfill(6),
                    "name": str(item.name), "eligible": False,
                    "reason": "分钟历史接口返回空数据；未取得该转债可复盘K线"})
                continue
            bars = bars.copy()
            bars["tradedate"] = bars["time"].dt.strftime("%Y-%m-%d")
            available_dates.update(bars["tradedate"].dropna().unique().tolist())
            cached.append((item, bars))
            provider.pause(cfg.request_pause_seconds)
        except Exception as exc:
            records.append({"tradedate": "", "symbol": str(item.symbol).zfill(6), "name": str(item.name),
                "eligible": False, "reason": f"分钟历史数据获取失败: {type(exc).__name__}: {exc}"})
    selected_dates = sorted(available_dates, reverse=True)[:days]
    if not selected_dates:
        records.append({"tradedate": "", "as_of": "", "symbol": "", "name": "",
            "eligible": False,
            "reason": f"未取得任何转债历史分钟数据；当前成交额前{top_universe}只均无可用历史K线或请求失败"})
    benchmark_all = pd.DataFrame()
    try:
        benchmark_fetch = getattr(provider, "get_market_benchmark_bars", None)
        if benchmark_fetch:
            benchmark_all = normalize_benchmark_frame(benchmark_fetch(period="5"))
    except Exception:
        benchmark_all = pd.DataFrame()
    for item, bars in cached:
        for replay_date in selected_dates:
            day = bars[bars["tradedate"] == replay_date].copy().reset_index(drop=True)
            if day.empty: continue
            market_day = benchmark_all[benchmark_all["time"].dt.strftime("%Y-%m-%d") == replay_date].copy() if not benchmark_all.empty else pd.DataFrame()
            for as_of in as_of_times:
                hhmm = as_of.replace(":", "")
                if len(hhmm) != 4 or not hhmm.isdigit(): raise ValueError(f"回放时点格式错误: {as_of}")
                cutoff = pd.Timestamp(f"{replay_date} {hhmm[:2]}:{hhmm[2:]}")
                past, future = day[day["time"] <= cutoff].copy(), day[day["time"] > cutoff].copy()
                market_past = market_day[market_day["time"] <= cutoff] if not market_day.empty else None
                metrics = calculate_metrics(past, replay_cfg, benchmark_frame=market_past)
                row = {"tradedate": replay_date, "as_of": f"{hhmm[:2]}:{hhmm[2:]}",
                    "symbol": str(item.symbol).zfill(6), "name": str(item.name), **metrics}
                if not past.empty:
                    entry = float(past.iloc[-1]["price"]); row["entry_price"] = entry
                    interval_diffs = day["time"].diff().dt.total_seconds().div(60)
                    interval_diffs = interval_diffs[(interval_diffs > 0) & (interval_diffs <= 30)]
                    bar_interval = max(1, int(round(float(interval_diffs.median())))) if not interval_diffs.empty else 1
                    for minutes in (15, 30, 60):
                        target_time = cutoff + pd.Timedelta(minutes=minutes)
                        target_bars = future[future["time"] >= target_time]
                        tolerance = pd.Timedelta(minutes=bar_interval)
                        if not target_bars.empty and target_bars.iloc[0]["time"] <= target_time + tolerance:
                            row[f"return_{minutes}m_pct"] = round((float(target_bars.iloc[0]["price"]) / entry - 1) * 100, 4)
                        else: row[f"return_{minutes}m_pct"] = None
                    if not future.empty:
                        row["close_return_pct"] = round((float(future.iloc[-1]["price"]) / entry - 1) * 100, 4)
                        row["max_favorable_pct"] = round((float(future["price"].max()) / entry - 1) * 100, 4)
                        row["max_adverse_pct"] = round((float(future["price"].min()) / entry - 1) * 100, 4)
                records.append(row)
    result = pd.DataFrame(records)
    if not result.empty and "score" in result.columns:
        result = result.sort_values(["tradedate", "as_of", "eligible", "score"],
            ascending=[False, True, False, False], na_position="last")
    return result, ",".join(selected_dates)
