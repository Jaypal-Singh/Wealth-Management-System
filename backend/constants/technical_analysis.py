"""
Central Constants for Technical Analysis Engine.
All tunable parameters, thresholds, and configuration values
used across technical.py, signal_engine.py, and options_analysis.py.
Optimized for Indian Index (Nifty, BankNifty, FinNifty, MidcpNifty, Sensex) trading.
"""

# ============================================================
# Indicator Periods
# ============================================================
EMA_FAST_PERIOD = 9        # Fast EMA period
EMA_SLOW_PERIOD = 21       # Slow EMA period
RSI_PERIOD = 14            # RSI lookback period
ADX_PERIOD = 14            # ADX lookback period
ATR_PERIOD = 14            # ATR lookback period
ATR_AVG_PERIOD = 20        # ATR moving average lookback period

# MACD Parameters
MACD_FAST_PERIOD = 12      # MACD fast EMA
MACD_SLOW_PERIOD = 26      # MACD slow EMA
MACD_SIGNAL_PERIOD = 9     # MACD signal line EMA

# ============================================================
# ADX Trend Classification Thresholds
# ============================================================
ADX_SIDEWAYS_THRESHOLD = 20    # Below this = sideways / no trend
ADX_TRENDING_THRESHOLD = 25    # Above this = strong trend

# ============================================================
# ATR Volatility Spike Detection
# ============================================================
ATR_EXTREME_MULTIPLIER = 2.0   # Current ATR > (this * ATR avg) = extreme volatility

# ============================================================
# RSI Regime-Adaptive Thresholds
# ============================================================
# Sideways market: Mean-reversion mode (conservative 30/70)
RSI_SIDEWAYS_OVERSOLD = 30     # RSI below this = oversold bounce signal (+1)
RSI_SIDEWAYS_OVERBOUGHT = 70   # RSI above this = overbought rejection (-1)

# Trending market: Momentum confirmation mode
RSI_TRENDING_MIDLINE = 50      # RSI above/below this determines momentum direction

# ============================================================
# Dynamic Weighting Matrix (per market regime)
# ============================================================
# Each dict maps indicator name -> weight multiplier for that regime.
# Indicator signals are -1, 0, or +1. Final score = sum(signal * weight).
REGIME_WEIGHTS = {
    "sideways": {
        "rsi":  2.0,     # Mean reversion is primary driver
        "macd": 0.25,    # Tiny influence to catch rare strong crossovers
        "ema":  0.25,    # Tiny influence — EMA crosses unreliable in chop
        "vwap": 0.5      # Static support/resistance reference
    },
    "trending": {
        "rsi":  0.5,     # Low — only momentum confirmation
        "macd": 1.5,     # High — best for momentum/trend following
        "ema":  1.0,     # Normal — trend direction confirmation
        "vwap": 1.0      # Normal — dynamic support/resistance
    },
    "weak_trend": {
        "rsi":  1.0,     # Equal weight
        "macd": 1.0,     # Equal weight
        "ema":  1.0,     # Equal weight
        "vwap": 1.0      # Equal weight
    }
}

# ============================================================
# Technical Bias Score Thresholds (per regime)
# ============================================================
# Sideways max possible: RSI(2.0) + MACD(0.25) + EMA(0.25) + VWAP(0.5) = 3.0
# Tightened to 2.0 (66%) — only trade strong mean-reversion signals in chop
BIAS_THRESHOLD_SIDEWAYS_BULL = 2.0
BIAS_THRESHOLD_SIDEWAYS_BEAR = -2.0

# Trending/Weak max possible: RSI(0.5/1) + MACD(1.5/1) + EMA(1.0) + VWAP(1.0) = 4.0
BIAS_THRESHOLD_TRENDING_BULL = 2.0
BIAS_THRESHOLD_TRENDING_BEAR = -2.0

# ============================================================
# PCR Sanity Bounds
# ============================================================
PCR_BULLISH_MIN = 0.7      # PCR below this when bullish = skip trade
PCR_BEARISH_MAX = 1.3      # PCR above this when bearish = skip trade

# ============================================================
# Candle History & Staleness
# ============================================================
# Dynamic per timeframe — API returns max ~2000 candles
CANDLE_HISTORY_DAYS_MAP = {
    'ONE_MINUTE': 3,          # 3 days × 375 candles/day ≈ 1,125 candles
    'FIVE_MINUTE': 7,         # 7 days × 75 candles/day ≈ 525 candles
    'FIFTEEN_MINUTE': 15,     # 15 days
    'THIRTY_MINUTE': 30,      # 30 days
    'ONE_HOUR': 60,           # 60 days
    'ONE_DAY': 365            # 1 year
}
# Default fallback
CANDLE_HISTORY_DAYS = 7               # How many days of candle history to fetch
MIN_CANDLES_REQUIRED = 35             # Minimum candles needed (MACD needs 26+9 = 35)
STALENESS_MULTIPLIER = 3             # Staleness threshold = interval_seconds * this

# ============================================================
# OI Snapshot Configuration
# ============================================================
OI_SNAPSHOT_TTL_SECONDS = 604800      # 7 days auto-expiry for OI snapshots

# ============================================================
# Interval Duration Mapping (seconds)
# ============================================================
INTERVAL_SECONDS = {
    'ONE_MINUTE': 60,
    'THREE_MINUTE': 180,
    'FIVE_MINUTE': 300,
    'TEN_MINUTE': 600,
    'FIFTEEN_MINUTE': 900,
    'THIRTY_MINUTE': 1800,
    'ONE_HOUR': 3600,
    'ONE_DAY': 86400
}
