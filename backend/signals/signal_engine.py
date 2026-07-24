import datetime
from models.instrument import Instrument
from services.angel_one_rest_api import rest_api
from signals.technical import calculate_ema, calculate_rsi, calculate_vwap, get_technical_score, calculate_adx, calculate_atr, calculate_atr_average, calculate_macd
from signals.options_analysis import calculate_pcr, check_pcr_sanity, check_oi_confirmation, OiSnapshot, update_oi_snapshots, classify_oi_buildup
from signals.trade_manager import generate_trade_plan
from constants.technical_analysis import (
    EMA_FAST_PERIOD, EMA_SLOW_PERIOD, RSI_PERIOD, ADX_PERIOD,
    ATR_PERIOD, ATR_AVG_PERIOD, ADX_SIDEWAYS_THRESHOLD, ADX_TRENDING_THRESHOLD,
    ATR_EXTREME_MULTIPLIER, CANDLE_HISTORY_DAYS, MIN_CANDLES_REQUIRED,
    STALENESS_MULTIPLIER, INTERVAL_SECONDS
)
from utils.logger import create_logger

logger = create_logger('SignalEngine')

# Map option chain index names to their official spot/index tokens used for candle fetching in Angel One
INDEX_TOKEN_MAP = {
    'NIFTY': {'token': '99926000', 'exch_seg': 'NSE', 'symbol': 'Nifty 50'},
    'BANKNIFTY': {'token': '99926009', 'exch_seg': 'NSE', 'symbol': 'Nifty Bank'},
    'FINNIFTY': {'token': '99926037', 'exch_seg': 'NSE', 'symbol': 'Nifty Fin Service'},
    'MIDCPNIFTY': {'token': '99926017', 'exch_seg': 'NSE', 'symbol': 'Nifty Midcap Select'},
    'SENSEX': {'token': '99919000', 'exch_seg': 'BSE', 'symbol': 'SENSEX'}
}

def run_phase1_engine(name, expirydate, interval='FIVE_MINUTE'):
    """
    Run Phase 1 Trading Strategy Engine:
    1. Technical Bias calculation
    2. OI Confirmation calculation
    3. PCR Sanity check
    4. Generate Final Signal (bullish, bearish, no_trade)
    """
    logger.info(f"Running Phase 1 Strategy for {name} (expiry: {expirydate}, interval: {interval})")
    
    # 1. Fetch underlying index details
    if name in INDEX_TOKEN_MAP:
        underlying_token = INDEX_TOKEN_MAP[name]['token']
        underlying_exch_seg = INDEX_TOKEN_MAP[name]['exch_seg']
        underlying_symbol = INDEX_TOKEN_MAP[name]['symbol']
    else:
        underlying = Instrument.objects(
            name=name,
            instrumenttype__in=['', 'AMXIDX', 'EQ'],
            exch_seg__in=['NSE', 'BSE']
        ).first()
        
        if not underlying:
            logger.error(f"Underlying instrument not found for name: {name}")
            return {
                "success": False,
                "message": f"Underlying instrument not found for name: {name}"
            }
        underlying_token = underlying.token
        underlying_exch_seg = underlying.exch_seg
        underlying_symbol = underlying.symbol
        
    # 2. Fetch candle data for technical indicators
    todate = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    fromdate = (datetime.datetime.now() - datetime.timedelta(days=CANDLE_HISTORY_DAYS)).strftime("%Y-%m-%d %H:%M")
    
    logger.info(f"Fetching underlying candles from {fromdate} to {todate}...")
    candles = rest_api.get_candle_data({
        'exchange': underlying_exch_seg,
        'symboltoken': underlying_token,
        'interval': interval,
        'fromdate': fromdate,
        'todate': todate
    })
    
    if not candles or len(candles) < MIN_CANDLES_REQUIRED:
        logger.error(f"Insufficient candle data (found {len(candles) if candles else 0}, need at least {MIN_CANDLES_REQUIRED})")
        return {
            "success": False,
            "message": f"Insufficient candle data (found {len(candles) if candles else 0}, need at least {MIN_CANDLES_REQUIRED})"
        }
        
    closes = [float(c[4]) for c in candles]
    
    # Calculate ADX, ATR, and ATR Moving Average FIRST (needed for dynamic weighting)
    adx_list = calculate_adx(candles, ADX_PERIOD)
    atr_list = calculate_atr(candles, ATR_PERIOD)
    atr_avg_list = calculate_atr_average(atr_list, ATR_AVG_PERIOD)
    
    latest_adx = adx_list[-1] if adx_list and adx_list[-1] is not None else 0.0
    latest_atr = atr_list[-1] if atr_list and atr_list[-1] is not None else 0.0
    latest_atr_avg = atr_avg_list[-1] if atr_avg_list and atr_avg_list[-1] is not None else 0.0
    
    # Classify trend strength based on ADX
    if latest_adx < ADX_SIDEWAYS_THRESHOLD:
        market_trend = "sideways"
    elif latest_adx > ADX_TRENDING_THRESHOLD:
        market_trend = "trending"
    else:
        market_trend = "weak_trend"
        
    # Check for extreme volatility (downtime/event/news spike)
    is_extreme_volatility = False
    if latest_atr and latest_atr_avg and latest_atr > ATR_EXTREME_MULTIPLIER * latest_atr_avg:
        is_extreme_volatility = True
        
    logger.info(f"Market State - Trend: {market_trend.upper()} (ADX: {latest_adx:.2f}), ATR: {latest_atr:.2f} (Avg: {latest_atr_avg:.2f}), Extreme Vol: {is_extreme_volatility}")
    
    # Calculate technical indicators
    ema9 = calculate_ema(closes, EMA_FAST_PERIOD)
    ema21 = calculate_ema(closes, EMA_SLOW_PERIOD)
    rsi = calculate_rsi(closes, RSI_PERIOD)
    vwap = calculate_vwap(candles)
    macd_line, signal_line, _ = calculate_macd(closes)
    
    # Calculate score & bias (with ADX-driven dynamic weights and MACD)
    tech_score, tech_bias, tech_details = get_technical_score(
        closes, vwap, rsi, ema9, ema21,
        adx_value=latest_adx, macd_line=macd_line, signal_line=signal_line
    )
    logger.info(f"Technical Analysis - Score: {tech_score}, Bias: {tech_bias}, Regime: {tech_details.get('regime', 'N/A')}")
    
    # 3. Fetch Option Chain instruments to find ATM and calculate PCR
    options_docs = Instrument.objects(
        name=name,
        expiry=expirydate,
        instrumenttype__in=['OPTIDX', 'OPTSTK']
    )
    
    if not options_docs:
        logger.warn(f"No options found for {name} with expiry {expirydate}")
        return {
            "success": False,
            "message": f"No options found for {name} with expiry {expirydate}"
        }
        
    option_tokens = [{
        'token': doc.token,
        'exch_seg': doc.exch_seg,
        'strike': doc.strike,
        'symbol': doc.symbol
    } for doc in options_docs]
    
    # 4. Fetch quotes for options
    logger.info(f"Fetching quotes for {len(option_tokens)} options...")
    quotes = rest_api.get_quotes(option_tokens)
    quote_map = {q['token']: q for q in quotes}
    
    # 5. Calculate PCR
    pcr, total_call_oi, total_put_oi = calculate_pcr(quotes, option_tokens)
    logger.info(f"PCR Calculated: {pcr:.2f} (Call OI: {total_call_oi}, Put OI: {total_put_oi})")
    
    # 6. Find ATM strike closest to current spot price
    underlying_quote = rest_api.get_single_quote(underlying_token, underlying_exch_seg)
    spot_price = underlying_quote['ltp'] if underlying_quote else closes[-1]
    logger.info(f"Current spot price: {spot_price}")
    
    unique_strikes = sorted(list(set(float(opt['strike']) / 100.0 for opt in option_tokens)))
    closest_strike = min(unique_strikes, key=lambda x: abs(x - spot_price))
    logger.info(f"ATM Strike selected: {closest_strike}")
    
    # Get CE and PE tokens for closest strike
    strike_str = f"{(closest_strike * 100):.6f}"
    ce_opt = next((opt for opt in option_tokens if opt['strike'] == strike_str and opt['symbol'].endswith('CE')), None)
    pe_opt = next((opt for opt in option_tokens if opt['strike'] == strike_str and opt['symbol'].endswith('PE')), None)
    
    ce_quote = quote_map.get(ce_opt['token']) if ce_opt else None
    pe_quote = quote_map.get(pe_opt['token']) if pe_opt else None

    # Extract current and previous candle timestamps from underlying index candles
    current_candle_timestamp = ""
    previous_candle_timestamp = ""
    is_stale = False
    
    if candles and len(candles) >= 2:
        current_candle_timestamp = candles[-1][0]
        previous_candle_timestamp = candles[-2][0]
        
        try:
            from dateutil.parser import parse as parse_date
            curr_dt = parse_date(current_candle_timestamp)
            prev_dt = parse_date(previous_candle_timestamp)
            time_diff = (curr_dt - prev_dt).total_seconds()
            
            # Map interval to seconds to calculate dynamic staleness threshold (interval * 3)
            interval_seconds_map = {
                'ONE_MINUTE': 60,
                'THREE_MINUTE': 180,
                'FIVE_MINUTE': 300,
                'FIFTEEN_MINUTE': 900,
                'THIRTY_MINUTE': 1800,
                'ONE_HOUR': 3600,
                'ONE_DAY': 86400
            }
            interval_secs = interval_seconds_map.get(interval, 300)
            staleness_threshold = interval_secs * 3
            
            # If difference is greater than the dynamic threshold (overnight/weekend or server downtime gap)
            if time_diff > staleness_threshold:
                is_stale = True
                logger.info(f"Staleness/Downtime/Overnight gap detected ({time_diff / 60:.1f} mins, threshold: {staleness_threshold / 60:.1f} mins). Disabling dynamic comparison for this cycle.")
        except Exception as parse_err:
            logger.warn(f"Failed to parse candle timestamps for staleness check: {parse_err}")
    else:
        logger.warn("Not enough candles fetched to resolve previous candle timestamp. Fallback to Neutral buildup.")

    # Calculate price change and OI change for ATM CE and PE options dynamically
    ce_buildup = "Neutral"
    pe_buildup = "Neutral"
    
    # Look up previous snapshots from DB matching the previous candle timestamp (if not stale and previous exists)
    prev_snapshots = {}
    if previous_candle_timestamp and not is_stale:
        tokens_to_fetch = []
        if ce_opt: tokens_to_fetch.append(ce_opt['token'])
        if pe_opt: tokens_to_fetch.append(pe_opt['token'])
        
        try:
            prev_snapshots = {s.token: s for s in OiSnapshot.objects(token__in=tokens_to_fetch, candle_timestamp=previous_candle_timestamp)}
        except Exception as query_err:
            logger.error(f"Error querying previous snapshots from database: {query_err}")

    # Classify CE ATM buildup (Sequence Safety: Read previous snapshot *before* writing new snapshot)
    if ce_quote:
        ce_token = ce_quote['token']
        prev_ce = prev_snapshots.get(ce_token)
        if prev_ce:
            ce_price_change = ce_quote['ltp'] - prev_ce.ltp
            ce_oi_change = ce_quote['oi'] - prev_ce.oi
            ce_buildup = classify_oi_buildup(ce_price_change, ce_oi_change)
            logger.info(f"ATM CE Buildup Calculated: {ce_buildup} (Price Chg: {ce_price_change:.2f}, OI Chg: {ce_oi_change})")
        else:
            logger.info(f"No previous snapshot found for CE option {ce_token} at {previous_candle_timestamp}. Classifying as Neutral.")
            
    # Classify PE ATM buildup (Sequence Safety: Read previous snapshot *before* writing new snapshot)
    if pe_quote:
        pe_token = pe_quote['token']
        prev_pe = prev_snapshots.get(pe_token)
        if prev_pe:
            pe_price_change = pe_quote['ltp'] - prev_pe.ltp
            pe_oi_change = pe_quote['oi'] - prev_pe.oi
            pe_buildup = classify_oi_buildup(pe_price_change, pe_oi_change)
            logger.info(f"ATM PE Buildup Calculated: {pe_buildup} (Price Chg: {pe_price_change:.2f}, OI Chg: {pe_oi_change})")
        else:
            logger.info(f"No previous snapshot found for PE option {pe_token} at {previous_candle_timestamp}. Classifying as Neutral.")

    # Finally, save/update current snapshots for ALL options in this chain to DB in bulk (Sequence Safety: Run *after* calculation)
    if current_candle_timestamp:
        update_oi_snapshots(quotes, current_candle_timestamp)

    logger.info(f"ATM Buildup - Call: {ce_buildup}, Put: {pe_buildup}")
    
    # 7. OI Confirmation Check
    oi_confirmed = check_oi_confirmation(tech_bias, ce_buildup, pe_buildup)
    logger.info(f"OI Confirmation: {oi_confirmed}")
    
    # 8. PCR Sanity check
    pcr_sane = check_pcr_sanity(tech_bias, pcr)
    logger.info(f"PCR Sanity Check: {pcr_sane}")
    
    # 9. Generate final signal
    final_signal = "no_trade"
    
    # Apply Trend and Volatility filters
    if market_trend == "sideways":
        logger.warn(f"Trade blocked: Sideways market detected (ADX: {latest_adx:.2f} < {ADX_SIDEWAYS_THRESHOLD})")
    elif is_extreme_volatility:
        logger.warn(f"Trade blocked: Extreme volatility spike detected (ATR: {latest_atr:.2f} > {ATR_EXTREME_MULTIPLIER}x Avg: {latest_atr_avg:.2f})")
    else:
        # Normal crossover strategy rules
        if tech_bias == "bullish" and oi_confirmed and pcr_sane:
            final_signal = "bullish"
        elif tech_bias == "bearish" and oi_confirmed and pcr_sane:
            final_signal = "bearish"
        
    logger.success(f"Final Strategy Signal: {final_signal}")
    
    # Generate dynamic 5-phase trade plan if a signal is triggered
    trade_plan = None
    if final_signal != "no_trade":
        trade_plan = generate_trade_plan(
            final_signal, spot_price, latest_atr, latest_adx, market_trend, candles
        )
    
    result = {
        "success": True,
        "underlying": {
            "name": name,
            "spot": spot_price,
            "tech_score": tech_score,
            "tech_bias": tech_bias,
            "details": tech_details,
            "market_state": {
                "adx": round(latest_adx, 2),
                "atr": round(latest_atr, 2),
                "atr_avg": round(latest_atr_avg, 2),
                "trend_state": market_trend,
                "is_extreme_volatility": is_extreme_volatility
            }
        },
        "options": {
            "expiry": expirydate,
            "pcr": round(pcr, 2),
            "pcr_sane": pcr_sane,
            "total_call_oi": total_call_oi,
            "total_put_oi": total_put_oi,
            "atm_strike": closest_strike,
            "ce_buildup": ce_buildup,
            "pe_buildup": pe_buildup,
            "oi_confirmed": oi_confirmed
        },
        "final_signal": final_signal,
        "trade_plan": trade_plan,
        "timestamp": datetime.datetime.now().isoformat()
    }
    
    return result


def run_dual_timeframe_engine(name, expirydate):
    """
    Evaluates Strategy Signals across BOTH 1-minute and 5-minute timeframes simultaneously.
    Returns combined signals dict with fast signal trigger selection.
    """
    res_1m = run_phase1_engine(name, expirydate, interval='ONE_MINUTE')
    res_5m = run_phase1_engine(name, expirydate, interval='FIVE_MINUTE')

    sig_1m = res_1m.get('final_signal') if (isinstance(res_1m, dict) and res_1m.get('success')) else 'no_trade'
    sig_5m = res_5m.get('final_signal') if (isinstance(res_5m, dict) and res_5m.get('success')) else 'no_trade'

    # Select active trigger (1m signal has fastest sensitivity, 5m confirms)
    active_result = res_1m if (sig_1m != 'no_trade') else res_5m
    if not active_result or not isinstance(active_result, dict) or not active_result.get('success'):
        active_result = res_5m if (isinstance(res_5m, dict) and res_5m.get('success')) else res_1m

    if not isinstance(active_result, dict):
        active_result = {}

    final_active_signal = active_result.get('final_signal', 'no_trade')

    return {
        'success': True,
        'signal_1m': sig_1m,
        'signal_5m': sig_5m,
        'active_timeframe': 'ONE_MINUTE' if (sig_1m != 'no_trade') else ('FIVE_MINUTE' if sig_5m != 'no_trade' else 'FIVE_MINUTE'),
        'final_signal': final_active_signal,
        'active_result': active_result,
        'result_1m': res_1m,
        'result_5m': res_5m
    }

