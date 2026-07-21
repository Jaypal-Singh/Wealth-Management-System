from constants.technical_analysis import (
    MACD_FAST_PERIOD, MACD_SLOW_PERIOD, MACD_SIGNAL_PERIOD,
    ADX_SIDEWAYS_THRESHOLD, ADX_TRENDING_THRESHOLD,
    REGIME_WEIGHTS,
    RSI_SIDEWAYS_OVERSOLD, RSI_SIDEWAYS_OVERBOUGHT, RSI_TRENDING_MIDLINE,
    BIAS_THRESHOLD_SIDEWAYS_BULL, BIAS_THRESHOLD_SIDEWAYS_BEAR,
    BIAS_THRESHOLD_TRENDING_BULL, BIAS_THRESHOLD_TRENDING_BEAR
)

def calculate_ema(prices, period):
    """
    Calculate Exponential Moving Average.
    """
    if len(prices) < period:
        return [None] * len(prices)
    
    alpha = 2.0 / (period + 1)
    ema = []
    
    # Initialize first value with SMA
    sma = sum(prices[:period]) / period
    for _ in range(period - 1):
        ema.append(None)
    ema.append(sma)
    
    for price in prices[period:]:
        next_ema = (price * alpha) + (ema[-1] * (1.0 - alpha))
        ema.append(next_ema)
        
    return ema

def calculate_rsi(prices, period=14):
    """
    Calculate Relative Strength Index (Welles Wilder method).
    """
    if len(prices) <= period:
        return [None] * len(prices)
        
    deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
    rsi = [None] * (period + 1)
    
    # First average gain/loss
    gains = [d if d > 0 else 0.0 for d in deltas[:period]]
    losses = [-d if d < 0 else 0.0 for d in deltas[:period]]
    
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    
    if avg_loss == 0:
        rs = float('inf')
    else:
        rs = avg_gain / avg_loss
        
    rsi.append(100.0 - (100.0 / (1.0 + rs)) if avg_loss != 0 else 100.0)
    
    for i in range(period, len(deltas)):
        delta = deltas[i]
        gain = delta if delta > 0 else 0.0
        loss = -delta if delta < 0 else 0.0
        
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        
        if avg_loss == 0:
            rsi.append(100.0)
        else:
            rs = avg_gain / avg_loss
            rsi.append(100.0 - (100.0 / (1.0 + rs)))
            
    return rsi

def calculate_vwap(candles):
    """
    Calculate Volume Weighted Average Price resetting daily.
    candles element format: [time, open, high, low, close, volume, ...]
    """
    vwap = []
    current_date = None
    cum_pv = 0.0
    cum_vol = 0.0
    
    for c in candles:
        ts = c[0]
        # Extract date YYYY-MM-DD
        date_str = ts.split('T')[0] if 'T' in ts else ts.split(' ')[0]
        
        if current_date != date_str:
            current_date = date_str
            cum_pv = 0.0
            cum_vol = 0.0
            
        high = float(c[2])
        low = float(c[3])
        close = float(c[4])
        volume = float(c[5]) if len(c) > 5 and c[5] is not None else 1.0
        
        tp = (high + low + close) / 3.0
        cum_pv += tp * volume
        cum_vol += volume
        
        if cum_vol == 0:
            vwap.append(close)
        else:
            vwap.append(cum_pv / cum_vol)
            
    return vwap

def calculate_macd(closes, fast=MACD_FAST_PERIOD, slow=MACD_SLOW_PERIOD, signal_period=MACD_SIGNAL_PERIOD):
    """
    Calculate MACD (Moving Average Convergence Divergence).
    Returns: (macd_line, signal_line, histogram) — each a list aligned with closes.
    """
    if len(closes) < slow + signal_period:
        n = len(closes)
        return [None] * n, [None] * n, [None] * n
        
    fast_ema = calculate_ema(closes, fast)
    slow_ema = calculate_ema(closes, slow)
    
    # MACD Line = Fast EMA - Slow EMA
    macd_line = []
    for i in range(len(closes)):
        if fast_ema[i] is not None and slow_ema[i] is not None:
            macd_line.append(fast_ema[i] - slow_ema[i])
        else:
            macd_line.append(None)
            
    # Signal Line = 9-period EMA of MACD Line (skip None values)
    valid_macd = [v for v in macd_line if v is not None]
    if len(valid_macd) < signal_period:
        n = len(closes)
        return macd_line, [None] * n, [None] * n
        
    signal_ema = calculate_ema(valid_macd, signal_period)
    
    # Rebuild signal line aligned with closes
    signal_line = []
    valid_idx = 0
    for i in range(len(closes)):
        if macd_line[i] is not None:
            signal_line.append(signal_ema[valid_idx] if valid_idx < len(signal_ema) else None)
            valid_idx += 1
        else:
            signal_line.append(None)
            
    # Histogram = MACD Line - Signal Line
    histogram = []
    for i in range(len(closes)):
        if macd_line[i] is not None and signal_line[i] is not None:
            histogram.append(macd_line[i] - signal_line[i])
        else:
            histogram.append(None)
            
    return macd_line, signal_line, histogram

def get_technical_score(closes, vwap, rsi, ema9, ema21, adx_value=None, macd_line=None, signal_line=None):
    """
    Compute Technical score and Technical Bias with dynamic weighting.
    
    Weights shift based on ADX market state:
      - Sideways  (ADX < 20):  RSI=2.0, MACD=0.25, EMA=0.25, VWAP=0.5
      - Trending  (ADX > 25):  RSI=0.5, MACD=1.5,  EMA=1.0,  VWAP=1.0
      - Weak Trend(ADX 20-25): RSI=1.0, MACD=1.0,  EMA=1.0,  VWAP=1.0
    
    RSI logic also adapts:
      - Sideways:  Mean-reversion (RSI < 30 -> +1, RSI > 70 -> -1, else 0)
      - Trending:  Momentum       (RSI > 50 -> +1, RSI < 50 -> -1)
    """
    # Safety checks
    if not closes or len(closes) == 0:
        return 0, "neutral", {}
        
    latest_close = closes[-1]
    latest_vwap = vwap[-1] if vwap else None
    latest_rsi = rsi[-1] if rsi else None
    latest_ema9 = ema9[-1] if ema9 else None
    latest_ema21 = ema21[-1] if ema21 else None
    latest_macd = macd_line[-1] if macd_line else None
    latest_signal = signal_line[-1] if signal_line else None
    
    # Determine market regime from ADX
    if adx_value is not None and adx_value < ADX_SIDEWAYS_THRESHOLD:
        regime = "sideways"
    elif adx_value is not None and adx_value > ADX_TRENDING_THRESHOLD:
        regime = "trending"
    else:
        regime = "weak_trend"
        
    # Dynamic weight matrix from constants
    w = REGIME_WEIGHTS[regime]
    
    # --- Individual indicator signals ---
    
    # EMA Crossover signal
    ema_signal = 0
    if latest_ema9 is not None and latest_ema21 is not None:
        ema_signal = 1 if latest_ema9 > latest_ema21 else -1
        
    # VWAP signal
    vwap_signal = 0
    if latest_vwap is not None:
        vwap_signal = 1 if latest_close > latest_vwap else -1
        
    # RSI signal (regime-adaptive)
    rsi_signal = 0
    if latest_rsi is not None:
        if regime == "sideways":
            # Mean-reversion: only signal at extreme levels
            if latest_rsi < RSI_SIDEWAYS_OVERSOLD:
                rsi_signal = 1   # Oversold bounce
            elif latest_rsi > RSI_SIDEWAYS_OVERBOUGHT:
                rsi_signal = -1  # Overbought rejection
            else:
                rsi_signal = 0   # Neutral chop zone
        else:
            # Trending/weak: momentum confirmation
            rsi_signal = 1 if latest_rsi > RSI_TRENDING_MIDLINE else -1
            
    # MACD Crossover signal
    macd_signal = 0
    if latest_macd is not None and latest_signal is not None:
        macd_signal = 1 if latest_macd > latest_signal else -1
        
    # --- Weighted score ---
    weighted_score = (
        (ema_signal * w["ema"]) +
        (vwap_signal * w["vwap"]) +
        (rsi_signal * w["rsi"]) +
        (macd_signal * w["macd"])
    )
    
    # --- Bias thresholds (regime-adaptive from constants) ---
    if regime == "sideways":
        bull_threshold = BIAS_THRESHOLD_SIDEWAYS_BULL
        bear_threshold = BIAS_THRESHOLD_SIDEWAYS_BEAR
    else:
        bull_threshold = BIAS_THRESHOLD_TRENDING_BULL
        bear_threshold = BIAS_THRESHOLD_TRENDING_BEAR
        
    if weighted_score >= bull_threshold:
        bias = "bullish"
    elif weighted_score <= bear_threshold:
        bias = "bearish"
    else:
        bias = "neutral"
        
    details = {
        "latest_close": latest_close,
        "latest_vwap": latest_vwap,
        "latest_rsi": latest_rsi,
        "latest_ema9": latest_ema9,
        "latest_ema21": latest_ema21,
        "latest_macd": round(latest_macd, 4) if latest_macd is not None else None,
        "latest_macd_signal": round(latest_signal, 4) if latest_signal is not None else None,
        "ema_signal": ema_signal,
        "vwap_signal": vwap_signal,
        "rsi_signal": rsi_signal,
        "macd_signal": macd_signal,
        "regime": regime,
        "weights": w,
        "weighted_score": round(weighted_score, 2)
    }
    
    return weighted_score, bias, details

def calculate_adx(candles, period=14):
    """
    Calculate Average Directional Index (ADX) over 14 periods.
    candles format: [time, open, high, low, close, volume, ...]
    """
    if len(candles) <= period * 2:
        return [None] * len(candles)
        
    tr = []
    plus_dm = []
    minus_dm = []
    
    for i in range(1, len(candles)):
        c_curr = candles[i]
        c_prev = candles[i-1]
        
        high_diff = float(c_curr[2]) - float(c_prev[2])
        low_diff = float(c_prev[3]) - float(c_curr[3])
        
        # True Range
        tr_val = max(
            float(c_curr[2]) - float(c_curr[3]),
            abs(float(c_curr[2]) - float(c_prev[4])),
            abs(float(c_curr[3]) - float(c_prev[4]))
        )
        tr.append(tr_val)
        
        # +DM and -DM
        if high_diff > low_diff and high_diff > 0:
            plus_dm.append(high_diff)
        else:
            plus_dm.append(0.0)
            
        if low_diff > high_diff and low_diff > 0:
            minus_dm.append(low_diff)
        else:
            minus_dm.append(0.0)
            
    # Wilder's smoothing technique
    smoothed_tr = [sum(tr[:period])]
    smoothed_plus_dm = [sum(plus_dm[:period])]
    smoothed_minus_dm = [sum(minus_dm[:period])]
    
    for i in range(period, len(tr)):
        smoothed_tr.append(smoothed_tr[-1] - (smoothed_tr[-1] / period) + tr[i])
        smoothed_plus_dm.append(smoothed_plus_dm[-1] - (smoothed_plus_dm[-1] / period) + plus_dm[i])
        smoothed_minus_dm.append(smoothed_minus_dm[-1] - (smoothed_minus_dm[-1] / period) + minus_dm[i])
        
    dx = []
    for i in range(len(smoothed_tr)):
        tr_val = smoothed_tr[i]
        p_dm = smoothed_plus_dm[i]
        m_dm = smoothed_minus_dm[i]
        
        plus_di = 100.0 * (p_dm / tr_val) if tr_val > 0 else 0.0
        minus_di = 100.0 * (m_dm / tr_val) if tr_val > 0 else 0.0
        
        di_diff = abs(plus_di - minus_di)
        di_sum = plus_di + minus_di
        
        dx_val = 100.0 * (di_diff / di_sum) if di_sum > 0 else 0.0
        dx.append(dx_val)
        
    # ADX is the smoothed average of DX
    if len(dx) < period:
        return [None] * len(candles)
        
    adx_values = [sum(dx[:period]) / period]
    for i in range(period, len(dx)):
        adx_values.append(adx_values[-1] - (adx_values[-1] / period) + dx[i])
        
    padding_needed = len(candles) - len(adx_values)
    return [None] * padding_needed + adx_values

def calculate_atr(candles, period=14):
    """
    Calculate Average True Range (ATR) over 14 periods.
    """
    if len(candles) <= period:
        return [None] * len(candles)
        
    tr = [0.0]
    for i in range(1, len(candles)):
        c_curr = candles[i]
        c_prev = candles[i-1]
        tr_val = max(
            float(c_curr[2]) - float(c_curr[3]),
            abs(float(c_curr[2]) - float(c_prev[4])),
            abs(float(c_curr[3]) - float(c_prev[4]))
        )
        tr.append(tr_val)
        
    atr = [sum(tr[1:period+1]) / period]
    for i in range(period + 1, len(tr)):
        val = (atr[-1] * (period - 1) + tr[i]) / period
        atr.append(val)
        
    padding_needed = len(candles) - len(atr)
    return [None] * padding_needed + atr

def calculate_atr_average(atr_list, period=20):
    """
    Calculate simple moving average of ATR.
    """
    if len(atr_list) < period:
        return [None] * len(atr_list)
        
    atr_avg = []
    for i in range(len(atr_list)):
        if i < period - 1 or atr_list[i] is None:
            atr_avg.append(None)
            continue
            
        window = [x for x in atr_list[i - period + 1 : i + 1] if x is not None]
        if len(window) < period:
            atr_avg.append(None)
        else:
            atr_avg.append(sum(window) / period)
            
    return atr_avg
