"""
Trade Manager — Dynamic Multi-Phase Trailing SL/TP System.
Computes intelligent price targets, stop losses, and dynamic adjustments.
"""
import math
from constants.trade_management import (
    INITIAL_SL_ATR_MULTIPLIER, NUM_PHASES, PHASE_PERCENTAGES,
    TRAILING_SL_ATR_BUFFER, ADX_RANGE_SCALING, ATR_FORWARD_CANDLES,
    PREDICTION_WEIGHTS, TREND_ACCELERATION_ADX_DELTA,
    TP_EXTENSION_ATR_MULTIPLIER, MOMENTUM_WEAKENING_HISTOGRAM_RATIO,
    SL_TIGHTEN_ATR_MULTIPLIER, SL_MAX_PERCENT, ATR_MAX_PERCENT
)
from utils.logger import create_logger

logger = create_logger('TradeManager')


def normalize_signal_type(signal_type):
    """
    Normalize signal type from various formats to 'BUY' or 'SELL'.
    Handles: 'bullish'/'bearish', 'BUY'/'SELL', 'BULLISH'/'BEARISH'
    """
    if not signal_type:
        return None
    s = str(signal_type).strip().upper()
    if s in ('BULLISH', 'BUY', 'LONG'):
        return 'BUY'
    elif s in ('BEARISH', 'SELL', 'SHORT'):
        return 'SELL'
    return None


def calculate_pivot_points(candles):
    """
    Calculate Standard Floor Pivot Points from the previous trading day's candles.
    Returns dict with pivot, R1-R3, S1-S3.
    candles format: [time, open, high, low, close, volume, ...]
    """
    if not candles or len(candles) < 2:
        return None

    # Group candles by date and find the last complete day
    day_data = {}
    for c in candles:
        ts = c[0]
        date_str = ts.split('T')[0] if 'T' in ts else ts.split(' ')[0]
        if date_str not in day_data:
            day_data[date_str] = {'highs': [], 'lows': [], 'closes': []}
        day_data[date_str]['highs'].append(float(c[2]))
        day_data[date_str]['lows'].append(float(c[3]))
        day_data[date_str]['closes'].append(float(c[4]))

    sorted_dates = sorted(day_data.keys())
    if len(sorted_dates) < 2:
        return None

    # Use the second-to-last complete day (previous day)
    prev_day = sorted_dates[-2]
    prev = day_data[prev_day]

    H = max(prev['highs'])
    L = min(prev['lows'])
    C = prev['closes'][-1]

    pivot = (H + L + C) / 3.0

    return {
        'pivot': round(pivot, 2),
        'R1': round(2 * pivot - L, 2),
        'R2': round(pivot + (H - L), 2),
        'R3': round(H + 2 * (pivot - L), 2),
        'S1': round(2 * pivot - H, 2),
        'S2': round(pivot - (H - L), 2),
        'S3': round(L - 2 * (H - pivot), 2),
        'prev_high': round(H, 2),
        'prev_low': round(L, 2)
    }


def calculate_vwap_bands(candles):
    """
    Calculate VWAP with ±1σ and ±2σ standard deviation bands for the current day.
    Returns dict with vwap, upper_1sd, lower_1sd, upper_2sd, lower_2sd.
    """
    if not candles:
        return None

    # Get today's candles only
    current_date = None
    cum_pv = 0.0
    cum_vol = 0.0
    cum_pv2 = 0.0  # For variance calculation

    for c in candles:
        ts = c[0]
        date_str = ts.split('T')[0] if 'T' in ts else ts.split(' ')[0]

        if current_date != date_str:
            current_date = date_str
            cum_pv = 0.0
            cum_vol = 0.0
            cum_pv2 = 0.0

        high = float(c[2])
        low = float(c[3])
        close = float(c[4])
        volume = float(c[5]) if len(c) > 5 and c[5] is not None else 1.0

        tp = (high + low + close) / 3.0
        cum_pv += tp * volume
        cum_vol += volume
        cum_pv2 += (tp ** 2) * volume

    if cum_vol == 0:
        return None

    vwap = cum_pv / cum_vol
    # Variance = E[X^2] - (E[X])^2
    variance = (cum_pv2 / cum_vol) - (vwap ** 2)
    std_dev = math.sqrt(max(variance, 0))

    return {
        'vwap': round(vwap, 2),
        'upper_1sd': round(vwap + std_dev, 2),
        'lower_1sd': round(vwap - std_dev, 2),
        'upper_2sd': round(vwap + 2 * std_dev, 2),
        'lower_2sd': round(vwap - 2 * std_dev, 2),
        'std_dev': round(std_dev, 2)
    }


def sanitize_atr(atr, entry_price):
    """
    Validate and cap ATR to a sane range relative to entry price.
    For Indian indices, ATR on 5m should be 10-40 pts (0.04%-0.17%).
    Max allowed: ATR_MAX_PERCENT of entry (prevents absurd SL/TP).
    """
    if not atr or atr <= 0:
        return None
    max_atr = entry_price * ATR_MAX_PERCENT
    if atr > max_atr:
        logger.warn(f"ATR {atr:.2f} exceeds max allowed ({max_atr:.2f} = {ATR_MAX_PERCENT*100}% of {entry_price:.2f}). Capping.")
        return max_atr
    return atr


def predict_price_range(entry, signal_type, atr, adx, market_trend, candles):
    """
    Predict realistic price movement range by combining multiple methods.
    Returns the final predicted range in points.
    """
    # Normalize signal type
    sig = normalize_signal_type(signal_type) or 'BUY'
    
    predictions = []
    weights = []

    # Method A: ATR × sqrt(N) — Statistical random walk model
    atr_range = atr * math.sqrt(ATR_FORWARD_CANDLES) if atr > 0 else 0
    if atr_range > 0:
        predictions.append(atr_range)
        weights.append(PREDICTION_WEIGHTS['atr_statistical'])

    # Method B: Distance to nearest Pivot level
    pivots = calculate_pivot_points(candles)
    pivot_distance = 0
    if pivots:
        if sig == 'BUY':
            # Find nearest resistance above entry
            resistances = [pivots['R1'], pivots['R2'], pivots['R3'], pivots['prev_high']]
            above = [r - entry for r in resistances if r > entry]
            if above:
                pivot_distance = min(above)  # Closest resistance
        else:
            # Find nearest support below entry
            supports = [pivots['S1'], pivots['S2'], pivots['S3'], pivots['prev_low']]
            below = [entry - s for s in supports if s < entry]
            if below:
                pivot_distance = min(below)  # Closest support

    if pivot_distance > 0:
        predictions.append(pivot_distance)
        weights.append(PREDICTION_WEIGHTS['pivot_distance'])

    # Method C: VWAP Band distance
    vwap_bands = calculate_vwap_bands(candles)
    vwap_distance = 0
    if vwap_bands:
        if sig == 'BUY':
            # Target = VWAP + 1σ (conservative) or + 2σ (aggressive)
            vwap_distance = max(vwap_bands['upper_1sd'] - entry, 0)
            if vwap_distance == 0:
                vwap_distance = max(vwap_bands['upper_2sd'] - entry, 0)
        else:
            vwap_distance = max(entry - vwap_bands['lower_1sd'], 0)
            if vwap_distance == 0:
                vwap_distance = max(entry - vwap_bands['lower_2sd'], 0)

    if vwap_distance > 0:
        predictions.append(vwap_distance)
        weights.append(PREDICTION_WEIGHTS['vwap_band'])

    # Fallback: minimum 3×ATR range if all else is 0
    if not predictions:
        predictions.append(atr * 3.0)
        weights.append(1.0)

    # Weighted average of all predictions
    total_weight = sum(weights)
    raw_range = sum(p * w for p, w in zip(predictions, weights)) / total_weight if total_weight > 0 else atr * 3.0

    # Method D: Scale by ADX trend strength
    adx_scale = ADX_RANGE_SCALING.get(market_trend, 1.0)
    final_range = raw_range * adx_scale

    # Floor: never less than 2×ATR (otherwise SL and TP overlap)
    final_range = max(final_range, atr * 2.0)
    
    # Ceiling: cap at SL_MAX_PERCENT * 4 of entry (range should not be insane)
    max_range = entry * SL_MAX_PERCENT * 4
    final_range = min(final_range, max_range)

    logger.info(f"Range Prediction — ATR Est: {atr_range:.1f}, Pivot Dist: {pivot_distance:.1f}, "
                f"VWAP Dist: {vwap_distance:.1f}, Raw: {raw_range:.1f}, "
                f"ADX Scale: {adx_scale}x, Final: {final_range:.1f} pts")

    return round(final_range, 2), pivots, vwap_bands


def generate_phase_targets(entry, predicted_range, signal_type):
    """
    Divide predicted range into N phase targets (based on PHASE_PERCENTAGES).
    Returns list of dicts: [{phase, price, hit, hit_time}, ...]
    """
    sig = normalize_signal_type(signal_type) or 'BUY'
    targets = []
    for i, pct in enumerate(PHASE_PERCENTAGES):
        distance = predicted_range * pct
        if sig == 'BUY':
            price = entry + distance
        else:
            price = entry - distance

        targets.append({
            'phase': i + 1,
            'price': round(price, 2),
            'pct': int(pct * 100),
            'hit': False,
            'hit_time': None
        })

    return targets


def calculate_initial_sl(entry, atr, signal_type):
    """
    Calculate initial stop loss using ATR buffer.
    Includes sanity bounds — SL never more than SL_MAX_PERCENT from entry.
    """
    sig = normalize_signal_type(signal_type) or 'BUY'
    sl_distance = atr * INITIAL_SL_ATR_MULTIPLIER
    
    # Sanity cap: SL distance should not exceed SL_MAX_PERCENT of entry
    max_sl_distance = entry * SL_MAX_PERCENT
    if sl_distance > max_sl_distance:
        logger.warn(f"SL distance {sl_distance:.2f} exceeds max ({max_sl_distance:.2f} = {SL_MAX_PERCENT*100}% of {entry:.2f}). Capping.")
        sl_distance = max_sl_distance
    
    if sig == 'BUY':
        sl = entry - sl_distance
    else:
        sl = entry + sl_distance

    return round(sl, 2)


def trail_stop_loss(current_phase, entry, targets, atr, signal_type):
    """
    Calculate new trailing SL based on which phase TP was just hit.
    Phase 0 = initial (no TP hit yet)
    Phase 1 = TP1 hit → SL moves to breakeven (entry)
    Phase 2+ = SL moves to previous TP - ATR buffer
    """
    sig = normalize_signal_type(signal_type) or 'BUY'
    
    if current_phase == 0:
        return calculate_initial_sl(entry, atr, sig)

    if current_phase == 1:
        # TP1 hit → move SL to breakeven
        return round(entry, 2)

    # Phase 2+: SL = previous_TP - (ATR × buffer)
    prev_tp = targets[current_phase - 2]['price']  # -2 because list is 0-indexed
    buffer = atr * TRAILING_SL_ATR_BUFFER

    if sig == 'BUY':
        new_sl = prev_tp - buffer
    else:
        new_sl = prev_tp + buffer

    return round(new_sl, 2)


def evaluate_dynamic_adjustments(adx_current, adx_prev, macd_histogram, atr, atr_avg):
    """
    Check if TPs should be extended or SL should be tightened.
    Returns dict with adjustment recommendations.
    """
    adjustments = {
        'extend_targets': False,
        'tighten_sl': False,
        'emergency_exit': False,
        'reason': None
    }

    # Check for extreme volatility → emergency exit
    if atr > 0 and atr_avg > 0 and atr > 2.0 * atr_avg:
        adjustments['emergency_exit'] = True
        adjustments['reason'] = f"EXTREME VOLATILITY SPIKE — ATR {atr:.1f} > 2x Avg {atr_avg:.1f}"
        return adjustments

    # Check for trend acceleration → extend targets
    if adx_prev is not None and adx_current is not None:
        adx_delta = adx_current - adx_prev
        if adx_delta > TREND_ACCELERATION_ADX_DELTA:
            adjustments['extend_targets'] = True
            adjustments['reason'] = f"Trend accelerating — ADX rose by {adx_delta:.1f}"
            return adjustments

    # Check for momentum weakening → tighten SL
    if macd_histogram and len(macd_histogram) >= 3:
        recent = [h for h in macd_histogram[-5:] if h is not None]
        if len(recent) >= 3:
            peak = max(abs(r) for r in recent)
            current = abs(recent[-1]) if recent[-1] is not None else 0
            if peak > 0 and current < peak * MOMENTUM_WEAKENING_HISTOGRAM_RATIO:
                adjustments['tighten_sl'] = True
                adjustments['reason'] = f"Momentum weakening — histogram shrunk to {current:.2f} from peak {peak:.2f}"

    return adjustments


def generate_trade_plan(signal_type, entry, atr, adx, market_trend, candles):
    """
    Master function: generates complete trade plan with N-phase targets and initial SL.
    Called by signal_engine after a valid signal is produced.
    """
    if signal_type == 'no_trade' or not signal_type:
        return None

    # Normalize signal type: bullish→BUY, bearish→SELL
    sig = normalize_signal_type(signal_type)
    if not sig:
        logger.error(f"Cannot generate trade plan: unknown signal_type '{signal_type}'")
        return None

    # Sanitize ATR — cap to sane range
    atr = sanitize_atr(atr, entry)
    if not atr:
        logger.error(f"Cannot generate trade plan: ATR is invalid/zero for entry {entry}")
        return None

    predicted_range, pivots, vwap_bands = predict_price_range(
        entry, sig, atr, adx, market_trend, candles
    )

    targets = generate_phase_targets(entry, predicted_range, sig)
    initial_sl = calculate_initial_sl(entry, atr, sig)
    
    # Final SL sanity check — must be within SL_MAX_PERCENT of entry
    sl_distance = abs(entry - initial_sl)
    max_allowed = entry * SL_MAX_PERCENT
    if sl_distance > max_allowed:
        logger.error(f"SL sanity FAILED: SL distance {sl_distance:.2f} > max allowed {max_allowed:.2f}. Rejecting trade.")
        return None

    trade_plan = {
        'signal_type': signal_type,
        'normalized_type': sig,
        'entry_price': round(entry, 2),
        'predicted_range': predicted_range,
        'targets': targets,
        'stop_loss': {
            'current': initial_sl,
            'initial': initial_sl,
            'phase': 0,
            'atr_at_entry': round(atr, 2)
        },
        'market_context': {
            'adx': round(adx, 2),
            'atr': round(atr, 2),
            'market_trend': market_trend,
            'pivots': pivots,
            'vwap_bands': vwap_bands
        },
        'status': 'active',
        'current_phase': 0
    }

    tp_prices = [t['price'] for t in targets]
    logger.info(f"Trade Plan Generated — {sig} @ {entry:.2f}, "
                f"Range: {predicted_range:.1f} pts, "
                f"SL: {initial_sl:.2f} ({sl_distance:.1f} pts), "
                f"TP1-TP{len(targets)}: {tp_prices}")

    return trade_plan
