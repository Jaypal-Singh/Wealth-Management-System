"""
Constants for Dynamic Multi-Phase Trailing SL/TP System.
All tunable parameters for trade management, target prediction, and trailing logic.
Optimized for Indian Index (Nifty, BankNifty, FinNifty, MidcpNifty, Sensex) intraday trading.
"""

# ============================================================
# SAFETY BOUNDS — Prevents catastrophic SL/TP calculation bugs
# ============================================================
# Maximum SL distance as a fraction of entry price.
# For Nifty ~24000: 1.5% = 360 pts max SL. Prevents insane SL values.
SL_MAX_PERCENT = 0.015

# Maximum ATR allowed as a fraction of entry price.
# For Nifty ~24000: 0.5% = 120 pts max ATR. Caps absurd ATR from bad data.
ATR_MAX_PERCENT = 0.005

# ============================================================
# Initial Stop Loss
# ============================================================
INITIAL_SL_ATR_MULTIPLIER = 1.8    # Initial SL = Entry ± (ATR × this)
# For 5m Nifty ATR ~15-25 pts: SL = 27-45 pts (good range)
# For 1m Nifty ATR ~5-10 pts: SL = 9-18 pts (bit tight but OK with breakeven trail)

# ============================================================
# Phase Target Distribution (Reduced from 5 to 3 for intraday)
# ============================================================
# 3 phases: TP1=30%, TP2=60%, TP3=100%
# Fewer targets = less noise, each target is more meaningful.
NUM_PHASES = 3
PHASE_PERCENTAGES = [0.30, 0.60, 1.00]

# ============================================================
# Trailing SL Buffer
# ============================================================
# After TPn is hit, new SL = TP(n-1) - (ATR × this buffer).
# Gives breathing room so normal pullback doesn't trigger SL.
TRAILING_SL_ATR_BUFFER = 0.5

# When TP1 is hit, SL moves to breakeven (entry price). No buffer needed.
# When TP2+ is hit, SL = previous TP - (ATR × TRAILING_SL_ATR_BUFFER)

# ============================================================
# ADX-Based Range Scaling
# ============================================================
# Strong trends predict larger moves, sideways predicts smaller.
ADX_RANGE_SCALING = {
    "sideways": 0.7,      # ADX < 20: reduce but don't halve (mean-reversion still valid)
    "weak_trend": 1.0,    # ADX 20-25: normal
    "trending": 1.5       # ADX > 25: 1.5x the predicted range
}

# ============================================================
# ATR Statistical Range Prediction
# ============================================================
# Forward candle lookahead for ATR × sqrt(N) calculation.
ATR_FORWARD_CANDLES = 9    # 9 × 5min = 45 min forward prediction (intraday sweet spot)

# ============================================================
# Prediction Method Weights
# ============================================================
# How much each prediction method contributes to final predicted range.
PREDICTION_WEIGHTS = {
    "atr_statistical": 0.40,   # ATR × sqrt(N) — primary statistical range
    "pivot_distance": 0.25,    # Distance to nearest pivot level
    "vwap_band": 0.25,         # Distance to VWAP ± σ band
    "fallback": 0.10           # Minimum ATR-based fallback
}

# ============================================================
# Dynamic Re-evaluation Thresholds
# ============================================================
# Trend Acceleration: If ADX increases by this much, extend remaining TPs
TREND_ACCELERATION_ADX_DELTA = 5.0
TP_EXTENSION_ATR_MULTIPLIER = 1.0   # Extend each remaining TP by ATR × this

# Momentum Weakening: If MACD histogram shrinks to this ratio of its peak
MOMENTUM_WEAKENING_HISTOGRAM_RATIO = 0.35  # Tighter than 0.5 — exit earlier to protect profit
SL_TIGHTEN_ATR_MULTIPLIER = 1.0     # Tighten SL to current_price - ATR × this

# ============================================================
# Signal Cooldown
# ============================================================
# Minimum candles between consecutive BUY/SELL signals to prevent chop noise.
# For "1 good trade per day" goal:
SIGNAL_COOLDOWN_CANDLES_1M = 120   # 120 × 1min = 2 hours gap
SIGNAL_COOLDOWN_CANDLES_5M = 30    # 30 × 5min = 2.5 hours gap

# Legacy (used if timeframe not specified)
SIGNAL_COOLDOWN_CANDLES = 30

# ============================================================
# Smart Exit Thresholds
# ============================================================
# Time-based exit: close trade if stuck (low PnL) for too long
STUCK_TRADE_MAX_MINUTES = 45         # Max minutes with < threshold PnL
STUCK_TRADE_PNL_THRESHOLD = 0.003    # 0.3% — if PnL stays between ±this, consider stuck

# Profit protection: move SL to breakeven once this PnL% is reached
# (don't wait for exact TP1 price — start protecting earlier)
BREAKEVEN_TRIGGER_PNL_PERCENT = 0.004  # 0.4% profit triggers breakeven SL

# Smart trailing: after TP1 hit, trail SL at current_high - (ATR × this)
SMART_TRAIL_ATR_MULTIPLIER = 1.0

# ============================================================
# Pivot Point Calculation
# ============================================================
# Standard Floor Pivot Points use previous day's High, Low, Close.
# No special constants needed — formula is fixed.

# ============================================================
# Timeframe-Specific Overrides
# ============================================================
# Override specific constants per timeframe for optimal performance.
TIMEFRAME_OVERRIDES = {
    'ONE_MINUTE': {
        'INITIAL_SL_ATR_MULTIPLIER': 2.5,     # Wider SL for noisy 1m
        'ATR_FORWARD_CANDLES': 15,             # 15 × 1min = 15 min forward
        'SIGNAL_COOLDOWN_CANDLES': 120,        # 120 × 1min = 2 hours
    },
    'FIVE_MINUTE': {
        'INITIAL_SL_ATR_MULTIPLIER': 1.8,     # Standard for 5m
        'ATR_FORWARD_CANDLES': 9,              # 9 × 5min = 45 min forward
        'SIGNAL_COOLDOWN_CANDLES': 30,         # 30 × 5min = 2.5 hours
    }
}
