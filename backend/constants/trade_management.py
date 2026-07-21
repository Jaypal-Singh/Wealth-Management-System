"""
Constants for Dynamic Multi-Phase Trailing SL/TP System.
All tunable parameters for trade management, target prediction, and trailing logic.
"""

# ============================================================
# Initial Stop Loss
# ============================================================
INITIAL_SL_ATR_MULTIPLIER = 2.0    # Initial SL = Entry ± (ATR × this)

# ============================================================
# Phase Target Distribution
# ============================================================
# Each value is the fraction of predicted_range for that phase's TP.
# 5 phases: TP1=20%, TP2=40%, TP3=60%, TP4=80%, TP5=100%
NUM_PHASES = 5
PHASE_PERCENTAGES = [0.20, 0.40, 0.60, 0.80, 1.00]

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
    "sideways": 0.5,      # ADX < 20: halve the predicted range
    "weak_trend": 1.0,    # ADX 20-25: normal
    "trending": 1.5       # ADX > 25: 1.5x the predicted range
}

# ============================================================
# ATR Statistical Range Prediction
# ============================================================
# Forward candle lookahead for ATR × sqrt(N) calculation.
ATR_FORWARD_CANDLES = 12   # 12 × 5min = 1 hour forward prediction

# ============================================================
# Prediction Method Weights
# ============================================================
# How much each prediction method contributes to final predicted range.
PREDICTION_WEIGHTS = {
    "atr_statistical": 0.35,   # ATR × sqrt(N) — statistical range
    "pivot_distance": 0.30,    # Distance to nearest pivot level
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
MOMENTUM_WEAKENING_HISTOGRAM_RATIO = 0.5
SL_TIGHTEN_ATR_MULTIPLIER = 1.0     # Tighten SL to current_price - ATR × this

# ============================================================
# Signal Cooldown (Frontend)
# ============================================================
# Minimum candles between consecutive BUY/SELL signals to prevent chop noise.
SIGNAL_COOLDOWN_CANDLES = 5   # 5 candles × 5min = 25 min minimum gap

# ============================================================
# Pivot Point Calculation
# ============================================================
# Standard Floor Pivot Points use previous day's High, Low, Close.
# No special constants needed — formula is fixed.
