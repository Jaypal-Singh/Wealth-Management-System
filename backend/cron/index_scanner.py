"""
Index Scanner — Automated Signal Scanning Cron for All Indian Indices.
Runs periodically during market hours to scan all indices for trading signals
and triggers auto-trades when signals are found.
"""
import json
import os
import datetime
from utils.logger import create_logger

logger = create_logger('IndexScanner')

# All supported indices from signal_engine.INDEX_TOKEN_MAP
SUPPORTED_INDICES = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'MIDCPNIFTY', 'SENSEX']

# Expiries file path
EXPIRIES_FILE = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'expiries.json'))


def get_nearest_expiry(index_name):
    """
    Get the nearest future expiry date for a given index from expiries.json.
    Returns expiry string like '28JUL2026' or None.
    """
    try:
        if not os.path.exists(EXPIRIES_FILE):
            logger.warn(f"expiries.json not found at {EXPIRIES_FILE}")
            return None

        with open(EXPIRIES_FILE, 'r') as f:
            expiries_data = json.load(f)

        index_expiries = expiries_data.get(index_name, [])
        if not index_expiries:
            return None

        # Parse and find nearest future expiry
        today = datetime.datetime.now().date()
        future_expiries = []

        for exp_str in index_expiries:
            try:
                exp_date = datetime.datetime.strptime(exp_str, '%d%b%Y').date()
                if exp_date >= today:
                    future_expiries.append((exp_date, exp_str))
            except ValueError:
                continue

        if not future_expiries:
            return None

        # Return the earliest future expiry
        future_expiries.sort(key=lambda x: x[0])
        return future_expiries[0][1]

    except Exception as e:
        logger.error(f"Error reading expiries for {index_name}: {e}")
        return None


def is_market_hours():
    """
    Check if current time is within Indian market hours.
    Market: 9:15 AM to 3:30 PM IST, Monday to Friday.
    """
    try:
        from pytz import timezone
        ist = timezone('Asia/Kolkata')
        now = datetime.datetime.now(ist)

        # Skip weekends
        if now.weekday() >= 5:  # Saturday = 5, Sunday = 6
            return False

        market_open = now.replace(hour=9, minute=15, second=0, microsecond=0)
        market_close = now.replace(hour=15, minute=30, second=0, microsecond=0)

        return market_open <= now <= market_close
    except Exception:
        # Fallback: assume market hours if timezone check fails
        return True


def run_signal_scan_all_indices():
    """
    Scan all supported indices for trading signals.
    For each index with auto-trade enabled users, runs dual timeframe engine.
    If signal found → triggers evaluate_and_trigger_auto_trade().
    
    Called by scheduler every 5 minutes during market hours.
    """
    if not is_market_hours():
        return

    logger.info("=" * 60)
    logger.info("Starting scheduled signal scan across all indices...")
    logger.info("=" * 60)

    try:
        from services.angel_one_rest_api import rest_api
        if not rest_api.is_initialized:
            logger.warn("REST API not initialized. Skipping scan.")
            return

        from signals.signal_engine import run_dual_timeframe_engine
        from signals.auto_trader import (
            is_auto_trade_enabled, evaluate_and_trigger_auto_trade,
            get_all_active_trades
        )
        from models.user import User

        # Find users with auto-trade enabled (defaults to True)
        all_users = User.objects()
        enabled_users = [str(u.id) for u in all_users if is_auto_trade_enabled(str(u.id))]
        if not enabled_users:
            logger.info("No users with auto-trade enabled. Skipping scan.")
            return

        logger.info(f"Auto-trade enabled for {len(enabled_users)} user(s)")

        scan_results = {}

        for index_name in SUPPORTED_INDICES:
            try:
                # Get nearest expiry
                expiry = get_nearest_expiry(index_name)
                if not expiry:
                    logger.warn(f"No valid expiry found for {index_name}. Skipping.")
                    continue

                logger.info(f"Scanning {index_name} (expiry: {expiry})...")

                # Run dual timeframe engine
                result = run_dual_timeframe_engine(index_name, expiry)

                if not result or not result.get('success'):
                    logger.warn(f"Signal scan failed for {index_name}")
                    scan_results[index_name] = {'signal': 'error', 'expiry': expiry}
                    continue

                final_signal = result.get('final_signal', 'no_trade')
                scan_results[index_name] = {
                    'signal': final_signal,
                    'signal_1m': result.get('signal_1m'),
                    'signal_5m': result.get('signal_5m'),
                    'conflict': result.get('conflict', False),
                    'expiry': expiry
                }

                if final_signal != 'no_trade':
                    logger.success(f"📊 SIGNAL FOUND: {index_name} → {final_signal.upper()}")

                    # Get current spot price from the active result
                    active_result = result.get('active_result', {})
                    current_price = active_result.get('underlying', {}).get('spot', 0)

                    if current_price > 0:
                        # Trigger auto-trade for all enabled users
                        for user_id in enabled_users:
                            # Check if user already has active trade on this index
                            existing_trades = get_all_active_trades(user_id)
                            trade_key = f"{user_id}_{index_name}"
                            if trade_key in existing_trades and existing_trades[trade_key].get('status') == 'active':
                                logger.info(f"User {user_id} already has active trade on {index_name}. Skipping.")
                                continue

                            try:
                                trade = evaluate_and_trigger_auto_trade(
                                    user_id=user_id,
                                    symbol=index_name,
                                    signal_result=result,
                                    current_price=current_price
                                )
                                if trade:
                                    logger.success(f"Auto-trade triggered for user {user_id} on {index_name}")
                            except Exception as trade_err:
                                logger.error(f"Failed to trigger auto-trade for user {user_id} on {index_name}: {trade_err}")
                else:
                    logger.info(f"{index_name}: no_trade (1m={result.get('signal_1m')}, 5m={result.get('signal_5m')})")

            except Exception as idx_err:
                logger.error(f"Error scanning {index_name}: {idx_err}")
                scan_results[index_name] = {'signal': 'error', 'error': str(idx_err)}

        # Summary log
        signals_found = [k for k, v in scan_results.items() if v.get('signal') not in ['no_trade', 'error']]
        logger.info(f"Scan complete. Signals found: {signals_found if signals_found else 'None'}")
        logger.info(f"Scan summary: {scan_results}")

    except Exception as e:
        logger.error(f"Critical error in index scanner: {e}")
