from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from .config import ScanConfig
from .indicators import calculate_metrics, normalize_minute_frame, normalize_benchmark_frame


def is_current_trading_day(frame: pd.DataFrame, trading_date) -> tuple[bool, str]:
    normalized = normalize_minute_frame(frame)
    if normalized.empty:
        return False, "分钟行情为空或缺少有效时间/成交字段"
    latest = normalized["time"].max()
    if latest.date() != trading_date:
        return False, f"分钟行情已过期：最新交易日期={latest.date()}，扫描日期={trading_date}（Asia/Shanghai）"
    return True, ""


class Scanner:
    def __init__(self, provider, config: ScanConfig | None = None):
        self.provider = provider
        self.config = config or ScanConfig()

    def run(self) -> pd.DataFrame:
        trading_date = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        universe = self.provider.get_universe().copy()
        universe_source = universe.attrs.get("data_source", "unknown")
        universe_rows_before_filters = int(len(universe))
        universe_complete = bool(universe.attrs.get("universe_complete", True))
        universe_warning = universe.attrs.get("universe_warning", "")
        required = {"symbol", "name", "trade", "amount"}
        if not required.issubset(universe.columns):
            raise RuntimeError(f"实时列表字段不符合预期，缺少: {sorted(required - set(universe.columns))}")
        universe["trade"] = pd.to_numeric(universe["trade"], errors="coerce")
        universe["amount"] = pd.to_numeric(universe["amount"], errors="coerce")
        universe = universe.dropna(subset=["trade", "amount"])
        universe = universe[(universe["trade"] > 0) & (universe["amount"] >= self.config.min_amount)]
        universe = universe.sort_values("amount", ascending=False).head(self.config.top_universe)
        benchmark = None
        benchmark_error = None
        try:
            benchmark = normalize_benchmark_frame(self.provider.get_market_benchmark_bars(period="1"))
        except Exception as exc:
            benchmark_error = f"沪深300指数数据获取失败: {type(exc).__name__}: {exc}"
        rows = []
        for i, item in enumerate(universe.itertuples(index=False), start=1):
            metadata = {
                "universe_source": universe_source,
                "universe_complete": universe_complete,
                "universe_rows_before_filters": universe_rows_before_filters,
                "universe_warning": universe_warning,
            }
            try:
                bars = self.provider.get_minute_bars(item.symbol)
                fresh, freshness_reason = is_current_trading_day(bars, trading_date)
                if not fresh:
                    rows.append({"symbol": item.symbol, "name": item.name, **metadata,
                                 "eligible": False, "reason": freshness_reason})
                elif benchmark is None or benchmark.empty:
                    rows.append({"symbol": item.symbol, "name": item.name, **metadata, "eligible": False,
                                 "reason": benchmark_error or "沪深300指数分钟行情为空"})
                else:
                    metrics = calculate_metrics(bars, self.config, benchmark_frame=benchmark)
                    rows.append({"symbol": item.symbol, "name": item.name, **metadata, **metrics})
            except Exception as exc:
                rows.append({"symbol": item.symbol, "name": item.name, **metadata, "eligible": False,
                             "reason": f"数据获取/计算失败: {type(exc).__name__}: {exc}"})
            if i < len(universe):
                self.provider.pause(self.config.request_pause_seconds)
        result = pd.DataFrame(rows)
        if not result.empty and "score" in result:
            result = result.sort_values(["eligible", "score"], ascending=[False, False], na_position="last")
        return result

    @staticmethod
    def save_report(result: pd.DataFrame, directory: str = "reports") -> Path:
        out_dir = Path(directory)
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{datetime.now():%Y-%m-%d}_candidates.csv"
        result.to_csv(path, index=False, encoding="utf-8-sig")
        return path
