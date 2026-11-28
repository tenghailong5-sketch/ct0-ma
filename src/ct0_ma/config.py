from dataclasses import dataclass


@dataclass(frozen=True)
class ScanConfig:
    top_universe: int = 80
    min_amount: float = 20_000_000
    min_amount_30m: float = 1_000_000
    min_score: float = 75.0
    lookback_minutes: int = 30
    slope_minutes: int = 15
    min_above_ratio: float = 0.70
    min_price_vwap_ratio: float = 1.000
    max_price_vwap_ratio: float = 1.012
    min_bars: int = 20
    request_pause_seconds: float = 0.25
    lot_size: int = 10
