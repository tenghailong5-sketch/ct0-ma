from dataclasses import dataclass


@dataclass(frozen=True)
class ScanConfig:
    # Cover the full exchange convertible-bond universe by default; amount
    # and signal-quality gates still remove illiquid/noisy instruments.
    top_universe: int = 328
    min_amount: float = 20_000_000
    min_amount_30m: float = 1_000_000
    min_score: float = 75.0
    lookback_minutes: int = 30
    slope_minutes: int = 15
    market_lookback_minutes: int = 60
    min_above_ratio: float = 0.70
    min_price_vwap_ratio: float = 1.000
    max_price_vwap_ratio: float = 1.012
    min_bars: int = 20
    request_pause_seconds: float = 0.15
    lot_size: int = 10
    max_volatility_pct_per_sqrt_min: float = 0.55
    hard_volatility_pct_per_sqrt_min: float = 1.00
    max_market_correlation: float = 0.90
    require_market_benchmark: bool = True
