import numpy as np
import pandas as pd


def normalize_minute_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame()

    df = frame.copy()
    # Prefer full timestamps; otherwise convert HHMM to a sortable synthetic time.
    if "time" not in df.columns and "trademin" in df.columns:
        hhmm = df["trademin"].astype(str).str.replace(":", "", regex=False).str.zfill(4)
        df["time"] = pd.to_datetime(
            "2000-01-01 " + hhmm.str.slice(0, 2) + ":" + hhmm.str.slice(2, 4),
            errors="coerce",
        )
    aliases = {
        "时间": "time", "成交量": "volume", "成交额": "amount",
        "最新价": "price", "收盘": "close", "开盘": "open",
        "最高": "high", "最低": "low", "vol": "volume",
    }
    # Keep trademin untouched when full time already exists to avoid duplicate labels.
    df = df.rename(columns=aliases)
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


def calc_vwap(df: pd.DataFrame, lot_size: int = 10) -> pd.Series:
    qty = pd.to_numeric(df["volume"], errors="coerce").cumsum() * lot_size
    amount = pd.to_numeric(df["amount"], errors="coerce").cumsum()
    return amount.div(qty.replace(0, np.nan))


def calculate_metrics(frame: pd.DataFrame, cfg) -> dict:
    df = normalize_minute_frame(frame)
    if len(df) < cfg.min_bars:
        return {"eligible": False, "reason": f"有效分钟数据不足: {len(df)}"}
    df["vwap"] = calc_vwap(df, cfg.lot_size)
    df = df.dropna(subset=["vwap"])
    window = df.tail(cfg.lookback_minutes)
    slope_window = df.tail(cfg.slope_minutes)
    if len(window) < cfg.lookback_minutes or len(slope_window) < cfg.slope_minutes:
        return {"eligible": False, "reason": "观察窗口不足"}

    x = np.arange(len(slope_window), dtype=float)
    slope = float(np.polyfit(x, slope_window["vwap"].to_numpy(), 1)[0])
    slope_pct_per_min = slope / float(slope_window["vwap"].mean()) * 100
    above_ratio = float((window["price"] >= window["vwap"]).mean())
    current_price = float(df.iloc[-1]["price"])
    current_vwap = float(df.iloc[-1]["vwap"])
    price_vwap_ratio = current_price / current_vwap if current_vwap else np.nan
    deviation_pct = (price_vwap_ratio - 1) * 100
    gaps = (window["price"] / window["vwap"] - 1) * 100
    max_below_pct = float(max(0, -gaps.min()))
    amount_30m = float(window["amount"].sum())

    trend_score = float(np.clip(25 * (slope_pct_per_min / 0.015), 0, 25))
    stability_score = 20 * above_ratio
    pullback_score = float(np.clip(20 - max_below_pct * 8, 0, 20))
    vol_ratio = float(window["volume"].mean() / max(df["volume"].tail(60).mean(), 1e-9))
    volume_score = float(np.clip(7.5 + (vol_ratio - 1) * 7.5, 0, 15))
    structure_score = 10.0 if window["price"].iloc[-1] >= window["price"].median() else 5.0
    liquidity_score = float(np.clip(amount_30m / 3_000_000 * 10, 0, 10))
    score = trend_score + stability_score + pullback_score + volume_score + structure_score + liquidity_score

    hard_ok = (
        slope > 0 and above_ratio >= cfg.min_above_ratio
        and cfg.min_price_vwap_ratio <= price_vwap_ratio <= cfg.max_price_vwap_ratio
        and amount_30m >= cfg.min_amount_30m
    )
    passed = bool(hard_ok and score >= cfg.min_score)
    return {
        "eligible": passed,
        "reason": "符合首版买点观察条件" if passed else "未通过硬性门槛或评分",
        "score": round(score, 2),
        "price": round(current_price, 4),
        "vwap": round(current_vwap, 4),
        "vwap_slope_pct_per_min": round(slope_pct_per_min, 5),
        "above_vwap_ratio": round(above_ratio, 3),
        "price_vwap_deviation_pct": round(deviation_pct, 3),
        "max_below_vwap_pct": round(max_below_pct, 3),
        "amount_30m": round(amount_30m, 2),
        "signal": "符合首版买点观察条件；等待回踩企稳后重新转强，不追高" if passed else "不提示买点",
    }
