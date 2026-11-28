import numpy as np
import pandas as pd


def normalize_minute_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame()
    df = frame.copy()
    aliases = {
        "时间": "time", "成交量": "volume", "成交额": "amount",
        "最新价": "price", "收盘": "close", "开盘": "open",
        "最高": "high", "最低": "low", "vol": "volume",
    }
    df = df.rename(columns=aliases)
    if "time" not in df.columns and "trademin" in df.columns:
        hhmm = df["trademin"].astype(str).str.replace(":", "", regex=False).str.zfill(4)
        df["time"] = pd.to_datetime(
            "2000-01-01 " + hhmm.str.slice(0, 2) + ":" + hhmm.str.slice(2, 4),
            errors="coerce",
        )
    required = {"time", "volume", "amount"}
    if not required.issubset(df.columns):
        raise ValueError(f"分钟行情缺少字段: {sorted(required - set(df.columns))}")
    if "price" not in df.columns:
        if "close" not in df.columns:
            raise ValueError("分钟行情缺少最新价/收盘价字段")
        df["price"] = df["close"]
    df["time"] = pd.to_datetime(df["time"], errors="coerce")
    for col in ("volume", "amount", "price"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["time", "volume", "amount", "price"])
    df = df[(df["volume"] > 0) & (df["amount"] > 0) & (df["price"] > 0)]
    return df.sort_values("time").drop_duplicates("time").reset_index(drop=True)


def normalize_benchmark_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize a real market-index minute feed; no synthetic fallback."""
    if frame is None or frame.empty:
        return pd.DataFrame(columns=["time", "price"])
    df = frame.copy().rename(columns={"时间": "time", "日期": "time", "收盘": "price", "close": "price"})
    if not {"time", "price"}.issubset(df.columns):
        raise ValueError(f"大盘指数分钟行情字段不完整: {list(frame.columns)}")
    df["time"] = pd.to_datetime(df["time"], errors="coerce")
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    return df.dropna(subset=["time", "price"]).query("price > 0").sort_values("time").drop_duplicates("time").reset_index(drop=True)


def calc_vwap(df: pd.DataFrame, lot_size: int = 10) -> pd.Series:
    qty = pd.to_numeric(df["volume"], errors="coerce").cumsum() * lot_size
    amount = pd.to_numeric(df["amount"], errors="coerce").cumsum()
    return amount.div(qty.replace(0, np.nan))


def _bar_interval_minutes(df: pd.DataFrame) -> int:
    diffs = df["time"].diff().dt.total_seconds().div(60)
    diffs = diffs[(diffs > 0) & (diffs <= 30)]
    return max(1, int(round(float(diffs.median())))) if not diffs.empty else 1


def calculate_metrics(frame: pd.DataFrame, cfg, benchmark_frame: pd.DataFrame | None = None) -> dict:
    df = normalize_minute_frame(frame)
    if df.empty:
        return {"eligible": False, "reason": "分钟行情为空"}
    interval = _bar_interval_minutes(df)
    lookback_n = max(3, int(np.ceil(cfg.lookback_minutes / interval)))
    slope_n = max(3, int(np.ceil(cfg.slope_minutes / interval)))
    min_bars = max(3, int(np.ceil(cfg.min_bars / interval)))
    if len(df) < min_bars:
        return {"eligible": False, "reason": f"有效行情数据不足: {len(df)}"}
    df["vwap"] = calc_vwap(df, cfg.lot_size)
    df = df.dropna(subset=["vwap"])
    window = df.tail(lookback_n)
    slope_window = df.tail(slope_n)
    if len(window) < lookback_n or len(slope_window) < slope_n:
        return {"eligible": False, "reason": "观察窗口不足"}

    # Trend: price slope, regression fit and consistency across both halves.
    x = np.arange(len(slope_window), dtype=float)
    prices = slope_window["price"].to_numpy(dtype=float)
    slope = float(np.polyfit(x, prices, 1)[0])
    slope_pct_per_min = slope / max(float(np.mean(prices)), 1e-9) * 100 / interval
    fitted = np.polyval(np.polyfit(x, prices, 1), x)
    ss_tot = float(np.sum((prices - prices.mean()) ** 2))
    trend_r2 = float(np.clip(1 - np.sum((prices - fitted) ** 2) / ss_tot, 0, 1)) if ss_tot > 1e-12 else 0.0
    half = max(2, len(slope_window) // 2)
    first_slope = float(np.polyfit(np.arange(half), prices[:half], 1)[0])
    second_x = np.arange(len(prices) - half)
    second_slope = float(np.polyfit(second_x, prices[half:], 1)[0]) if len(prices) - half >= 2 else first_slope
    slope_consistency = float((first_slope > 0) and (second_slope > 0))

    above_ratio = float((window["price"] >= window["vwap"]).mean())
    current_price = float(df.iloc[-1]["price"])
    current_vwap = float(df.iloc[-1]["vwap"])
    price_vwap_ratio = current_price / current_vwap if current_vwap else np.nan
    deviation_pct = (price_vwap_ratio - 1) * 100
    gaps = (window["price"] / window["vwap"] - 1) * 100
    max_below_pct = float(max(0, -gaps.min()))
    amount_lookback = float(window["amount"].sum())
    returns = window["price"].pct_change().dropna()
    volatility = float(returns.std(ddof=1) * 100 / np.sqrt(interval)) if len(returns) >= 2 else np.nan
    peak = window["price"].cummax()
    max_drawdown_pct = float(((window["price"] / peak) - 1).min() * 100)
    vol_reference = cfg.max_volatility_pct_per_sqrt_min
    # Spread trading needs movement: reward a tradable volatility band,
    # while tapering both dead markets and disorderly volatility.
    if np.isfinite(volatility):
        if volatility < 0.15:
            volatility_score = float(5.0 * volatility / 0.15)
        elif volatility <= vol_reference:
            volatility_score = float(5.0 + 10.0 * (volatility - 0.15) / max(vol_reference - 0.15, 1e-9))
        else:
            volatility_score = float(np.clip(15.0 * (1.0 - (volatility - vol_reference) / max(cfg.hard_volatility_pct_per_sqrt_min - vol_reference, 1e-9)), 0, 15))
    else:
        volatility_score = 0.0

    # Relative strength and synchronization versus CSI 300 (000300).
    market = normalize_benchmark_frame(benchmark_frame)
    market_corr = np.nan
    relative_strength_pct = np.nan
    market_available = False
    market_window_n = max(8, int(np.ceil(cfg.market_lookback_minutes / interval)))
    if not market.empty:
        # Free bond and index feeds may timestamp the same 5-minute bar
        # at slightly different edges. Match nearest bars within half a bar.
        bond_slice = df.tail(market_window_n + 1)[["time", "price"]].rename(columns={"price": "bond_price"}).sort_values("time")
        market_slice = market[["time", "price"]].rename(columns={"price": "market_price"}).sort_values("time")
        tolerance = pd.Timedelta(minutes=max(1, int(np.ceil(interval / 2))))
        aligned = pd.merge_asof(
            bond_slice, market_slice, on="time", direction="nearest", tolerance=tolerance,
        ).dropna(subset=["market_price"]).tail(market_window_n + 1)
        if len(aligned) >= 9:
            bond_ret = aligned["bond_price"].pct_change().dropna()
            market_ret = aligned["market_price"].pct_change().dropna()
            if len(bond_ret) >= 8 and bond_ret.std() > 1e-12 and market_ret.std() > 1e-12:
                market_corr = float(np.corrcoef(bond_ret, market_ret)[0, 1])
                relative_strength_pct = float(
                    ((aligned["bond_price"].iloc[-1] / aligned["bond_price"].iloc[0]) /
                     (aligned["market_price"].iloc[-1] / aligned["market_price"].iloc[0]) - 1) * 100
                )
                market_available = np.isfinite(market_corr) and np.isfinite(relative_strength_pct)

    # Fixed 100-point framework: trend 15, fit 15, VWAP stability 15,
    # pullback 10, volatility 15, market independence 15, volume 5,
    # price structure 5, liquidity 5.
    trend_score = float(np.clip(15 * slope_pct_per_min / 0.012, 0, 15))
    quality_score = 15 * trend_r2 * slope_consistency
    stability_score = 15 * above_ratio
    pullback_score = float(np.clip(10 - max_below_pct * 5, 0, 10))
    volume_reference = max(float(df["volume"].tail(max(lookback_n * 2, 3)).mean()), 1e-9)
    volume_recent = float(window["volume"].tail(max(2, lookback_n // 3)).mean())
    volume_score = float(np.clip(2.5 + (volume_recent / volume_reference - 1) * 5, 0, 5))
    structure_score = 5.0 if current_price >= float(window["price"].median()) else 0.0
    liquidity_score = float(np.clip(amount_lookback / max(cfg.min_amount_30m, 1) * 5, 0, 5))
    if market_available:
        relative_score = float(np.clip(7.5 + relative_strength_pct * 2.5, 0, 15))
        if market_corr >= cfg.max_market_correlation and relative_strength_pct <= 0:
            relative_score = min(relative_score, 2.0)
    else:
        relative_score = 0.0
    score = (trend_score + quality_score + stability_score + pullback_score +
             volatility_score + relative_score + volume_score + structure_score + liquidity_score)

    hard_ok = (
        slope > 0 and slope_consistency > 0 and above_ratio >= cfg.min_above_ratio
        and cfg.min_price_vwap_ratio <= price_vwap_ratio <= cfg.max_price_vwap_ratio
        and amount_lookback >= cfg.min_amount_30m
        and np.isfinite(volatility) and volatility <= cfg.hard_volatility_pct_per_sqrt_min
        and (market_available or not cfg.require_market_benchmark)
        and not (market_available and market_corr >= cfg.max_market_correlation and relative_strength_pct <= 0)
    )
    passed = bool(hard_ok and score >= cfg.min_score)
    reasons = []
    if not slope_consistency: reasons.append("斜率前后段不一致")
    if not np.isfinite(volatility): reasons.append("波动率样本不足")
    elif volatility > cfg.hard_volatility_pct_per_sqrt_min: reasons.append("短周期波动过大")
    if not market_available and cfg.require_market_benchmark: reasons.append("缺少有效沪深300同步性数据")
    elif market_available and market_corr >= cfg.max_market_correlation and relative_strength_pct <= 0:
        reasons.append("与大盘高度同步且没有超额强度")
    if not hard_ok and not reasons: reasons.append("未通过硬性门槛")
    if passed and not market_available:
        pass_reason = "趋势和波动条件通过；大盘独立性未验证（仅探索性结果）"
        signal_text = "探索性筛选通过；大盘独立性未验证，不作为完整买点"
    elif passed:
        pass_reason = "趋势、波动及大盘独立性均通过"
        signal_text = "通过风险过滤；等待回踩企稳后转强，不追高"
    else:
        pass_reason = "；".join(reasons) or "评分不足"
        signal_text = "不提示买点"

    return {
        "eligible": passed, "reason": pass_reason,
        "score": round(score, 2), "price": round(current_price, 4), "vwap": round(current_vwap, 4),
        "bar_interval_minutes": interval, "vwap_slope_pct_per_min": round(slope_pct_per_min, 5),
        "trend_r2": round(trend_r2, 3), "slope_consistency": bool(slope_consistency),
        "above_vwap_ratio": round(above_ratio, 3), "price_vwap_deviation_pct": round(deviation_pct, 3),
        "max_below_vwap_pct": round(max_below_pct, 3), "amount_30m": round(amount_lookback, 2),
        "volatility_pct_per_sqrt_min": round(volatility, 4) if np.isfinite(volatility) else None,
        "elasticity_score": round(volatility_score, 2),
        "max_drawdown_pct": round(max_drawdown_pct, 4),
        "market_correlation": round(market_corr, 3) if np.isfinite(market_corr) else None,
        "relative_strength_pct": round(relative_strength_pct, 4) if np.isfinite(relative_strength_pct) else None,
        "market_benchmark_available": market_available,
        "signal": signal_text,
    }
