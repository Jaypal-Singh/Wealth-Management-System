"""
Auto-Trader Engine for Paper Trading.
Executes paper trades based on Phase 1 Strategy Signals, updates active trades with live tick prices,
trails stop losses phase-by-phase, and closes trades automatically on SL/TP hits.
"""
import time
import datetime
from models.order import Order
from models.user import User
from signals.trade_manager import generate_trade_plan, trail_stop_loss
from utils.logger import create_logger
from utils.csv_logger import log_trade_to_csv
from utils.telegram_notifier import send_telegram_message

logger = create_logger('AutoTrader')

# Global in-memory cache for active auto-trades per user and symbol
# Format: { f"{user_id}_{symbol}": trade_dict }
active_auto_trades = {}
# Symbol index map for O(1) tick lookup: { symbol: set([trade_key_1, trade_key_2]) }
symbol_trades_map = {}
# Global toggle status: { user_id: True/False }
auto_trade_enabled_map = {}


def is_auto_trade_enabled(user_id):
    """Check if auto-trader is enabled for given user ID."""
    return auto_trade_enabled_map.get(str(user_id), False)


def set_auto_trade_enabled(user_id, enabled):
    """Enable or disable auto-trader for given user ID."""
    auto_trade_enabled_map[str(user_id)] = bool(enabled)
    logger.info(f"Auto-Trader status set to {enabled} for user {user_id}")
    return auto_trade_enabled_map[str(user_id)]


def get_active_trade(user_id, symbol):
    """Retrieve active trade dict for given user and symbol."""
    key = f"{str(user_id)}_{symbol}"
    return active_auto_trades.get(key)


def get_all_active_trades(user_id=None):
    """Retrieve all active trades, optionally filtered by user_id."""
    if user_id:
        u_str = str(user_id)
        return {k: v for k, v in active_auto_trades.items() if k.startswith(f"{u_str}_")}
    return active_auto_trades


def evaluate_and_trigger_auto_trade(user_id, symbol, signal_result, current_price, socketio=None):
    """
    Check if signal justifies opening a paper trade automatically.
    Called when signal_engine produces a valid 'bullish' or 'bearish' signal.
    Supports signals evaluated on 1min and 5min timeframes.
    """
    u_str = str(user_id)
    if not is_auto_trade_enabled(u_str):
        return None

    # Handle dual timeframe payload or single signal payload
    if isinstance(signal_result, dict) and 'final_signal' in signal_result:
        signal_type = signal_result.get('final_signal')
        if signal_type == 'no_trade' and signal_result.get('active_result'):
            signal_type = signal_result['active_result'].get('final_signal')
    else:
        signal_type = signal_result.get('signal') or signal_result.get('final_signal')

    if signal_type not in ['bullish', 'bearish']:
        return None

    key = f"{u_str}_{symbol}"

    # Check if there is already an active trade for this symbol
    existing_trade = active_auto_trades.get(key)
    if existing_trade and existing_trade.get('status') == 'active':
        # If signal type is the same, keep position; if opposite signal, close existing first
        if existing_trade.get('signal_type') == signal_type:
            logger.info(f"Auto-Trader: Active {signal_type} trade already running for {symbol}")
            return existing_trade
        else:
            logger.info(f"Auto-Trader: Signal flipped to {signal_type}, closing existing trade...")
            close_auto_trade(key, current_price, reason="SIGNAL_FLIPPED", socketio=socketio)

    user = User.objects(id=user_id).first()
    if not user:
        logger.error(f"Auto-Trader: User {user_id} not found")
        return None

    # Check balance
    quantity = 1  # 1 contract / lot by default
    trade_price = float(current_price)
    estimated_cost = trade_price * quantity

    if user.tradingBalance < estimated_cost:
        logger.warn(f"Auto-Trader: Insufficient balance ({user.tradingBalance}) for cost {estimated_cost}")
        return None

    # Calculate ATR, ADX, Market Trend from signal metadata if available
    indicators = signal_result.get('indicators') or signal_result.get('underlying', {}).get('market_state', {})
    atr = indicators.get('atr') or (trade_price * 0.005) # fallback 0.5%
    adx = indicators.get('adx') or 25.0
    market_trend = indicators.get('trend_state') or indicators.get('market_trend') or 'strong_uptrend'
    candles = signal_result.get('raw_candles', [])

    # Generate 5-phase trade plan
    trade_plan = generate_trade_plan(signal_type, trade_price, atr, adx, market_trend, candles)
    if not trade_plan:
        return None

    transaction_type = 'BUY' if signal_type == 'bullish' else 'SELL'
    
    # Save base order to database
    order = Order(
        userId=user,
        variety='NORMAL',
        tradingsymbol=symbol,
        symboltoken=signal_result.get('symbol_token', '0'),
        transactiontype=transaction_type,
        exchange='NSE',
        ordertype='MARKET',
        producttype='INTRADAY',
        price=trade_price,
        marketPriceAtOrder=trade_price,
        quantity=quantity,
        filledShares=quantity,
        unfilledShares=0,
        averagePrice=trade_price,
        orderstatus='complete',
        angelOrderId='AUTO-PAPER-' + str(int(time.time() * 1000)),
        uniqueorderid='AUTO-UID-' + str(int(time.time() * 1000)),
        message=f"Auto-Traded {signal_type.upper()} at {trade_price}",
        tag='ALGO_AUTO_TRADE'
    )

    # Deduct balance
    user.tradingBalance -= estimated_cost
    user.save()
    order.save()

    # Create active trade dict
    trade_record = {
        'trade_id': str(order.id),
        'user_id': u_str,
        'symbol': symbol,
        'signal_type': signal_type,
        'transaction_type': transaction_type,
        'entry_price': trade_price,
        'current_price': trade_price,
        'quantity': quantity,
        'trade_plan': trade_plan,
        'current_phase': 0,
        'current_sl': trade_plan['stop_loss']['initial'],
        'initial_sl': trade_plan['stop_loss']['initial'],
        'status': 'active',
        'pnl': 0.0,
        'pnl_pct': 0.0,
        'created_at': datetime.datetime.utcnow().isoformat(),
        'updated_at': datetime.datetime.utcnow().isoformat()
    }

    active_auto_trades[key] = trade_record
    if symbol not in symbol_trades_map:
        symbol_trades_map[symbol] = set()
    symbol_trades_map[symbol].add(key)

    logger.success(f"🚀 AUTO-TRADE OPENED: {signal_type.upper()} {symbol} @ {trade_price} | SL: {trade_record['current_sl']}")

    # Send Telegram notification for trade entry
    try:
        targets_list = trade_plan.get('targets', [])
        tp_lines = []
        for t in targets_list:
            tp_lines.append(f"🎯 <b>TP{t['phase']}:</b> ₹{t['price']:.2f}")
        tp_str = "\n".join(tp_lines)
        
        direction_emoji = '🟢 Buy CALL' if signal_type == 'bullish' else '🔴 Buy PUT'
        
        telegram_msg = (
            f"🚀 <b>ALGO TRADE OPENED</b> 🚀\n\n"
            f"<b>Symbol:</b> {symbol}\n"
            f"<b>Direction:</b> {signal_type.upper()} ({direction_emoji})\n"
            f"<b>Entry Price:</b> ₹{trade_price:.2f}\n"
            f"<b>Stop Loss:</b> ₹{trade_record['current_sl']:.2f}\n\n"
            f"<b>Targets:</b>\n{tp_str}\n\n"
            f"<i>Time: {datetime.datetime.now().strftime('%Y-%m-%d %I:%M:%S %p')} IST</i>"
        )
        send_telegram_message(telegram_msg)
    except Exception as telegram_err:
        logger.error(f"Failed to send Telegram trade-opened notification: {telegram_err}")

    if socketio:
        socketio.emit('auto_trade_opened', trade_record)

    return trade_record


def process_live_price_tick(symbol, current_price, socketio=None):
    """
    Process incoming price ticks for all active trades matching the symbol using O(1) index lookup.
    Updates P&L, checks TP targets phase progression, trails Stop Loss, and handles auto square-off.
    """
    price = float(current_price)
    if price <= 0:
        return

    active_keys = symbol_trades_map.get(symbol, set())
    if not active_keys:
        return

    keys_to_process = [k for k in list(active_keys) if k in active_auto_trades and active_auto_trades[k]['status'] == 'active']
    
    
    for key in keys_to_process:
        trade = active_auto_trades.get(key)
        if not trade:
            continue

        entry = trade['entry_price']
        signal_type = trade['signal_type']
        trade['current_price'] = price
        trade['updated_at'] = datetime.datetime.utcnow().isoformat()

        # Calculate current un-realized P&L
        if signal_type == 'bullish':
            pnl = (price - entry) * trade['quantity']
            pnl_pct = ((price - entry) / entry) * 100
        else:
            pnl = (entry - price) * trade['quantity']
            pnl_pct = ((entry - price) / entry) * 100

        trade['pnl'] = round(pnl, 2)
        trade['pnl_pct'] = round(pnl_pct, 2)

        trade_plan = trade['trade_plan']
        targets = trade_plan['targets']
        current_phase = trade['current_phase']
        atr = trade_plan['market_context']['atr']

        # ---------------------------------------------------------------------
        # 1. Check TP Target Phase Progression
        # ---------------------------------------------------------------------
        new_phase = current_phase
        for t in targets:
            tp_price = t['price']
            is_hit = (price >= tp_price) if signal_type == 'bullish' else (price <= tp_price)
            if is_hit:
                if not t['hit']:
                    t['hit'] = True
                    t['hit_time'] = datetime.datetime.utcnow().isoformat()
                    logger.success(f"🎯 Auto-Trade {symbol}: TP{t['phase']} ({t['pct']}%) HIT at {price}!")
                if t['phase'] > new_phase:
                    new_phase = t['phase']

        # If phase updated, trail stop loss
        if new_phase > current_phase:
            trade['current_phase'] = new_phase
            trade_plan['current_phase'] = new_phase
            
            # Trailed SL logic based on new phase
            new_sl = trail_stop_loss(new_phase, entry, targets, atr, signal_type.upper())
            trade['current_sl'] = new_sl
            trade_plan['stop_loss']['current'] = new_sl
            trade_plan['stop_loss']['phase'] = new_phase
            logger.info(f"🛡️ Auto-Trade {symbol}: SL Trailed to {new_sl} (Phase {new_phase})")

        # ---------------------------------------------------------------------
        # 2. Check Exit Conditions (Stop Loss or Final TP5 Hit)
        # ---------------------------------------------------------------------
        current_sl = trade['current_sl']
        sl_hit = (price <= current_sl) if signal_type == 'bullish' else (price >= current_sl)
        tp5_hit = targets[-1]['hit'] if targets else False

        if sl_hit or tp5_hit:
            exit_reason = "TARGET_5_REACHED" if tp5_hit else ("STOPPED_IN_PROFIT" if current_phase >= 1 else "STOP_LOSS_HIT")
            close_auto_trade(key, price, reason=exit_reason, socketio=socketio)
        else:
            if socketio:
                socketio.emit('auto_trade_updated', trade)


def close_auto_trade(key, exit_price, reason="MANUAL_EXIT", socketio=None):
    """
    Executes square-off for an active paper trade.
    Updates DB order status, credits trading balance, and broadcasts socket update.
    """
    trade = active_auto_trades.get(key)
    if not trade or trade['status'] != 'active':
        return None

    symbol = trade.get('symbol')
    if symbol and symbol in symbol_trades_map:
        symbol_trades_map[symbol].discard(key)
        if not symbol_trades_map[symbol]:
            symbol_trades_map.pop(symbol, None)

    u_str = trade['user_id']
    user = User.objects(id=u_str).first()
    
    trade['status'] = 'closed'
    trade['exit_price'] = round(float(exit_price), 2)
    trade['exit_reason'] = reason
    trade['closed_at'] = datetime.datetime.utcnow().isoformat()

    # Final P&L calculation
    entry = trade['entry_price']
    qty = trade['quantity']
    if trade['signal_type'] == 'bullish':
        final_pnl = (trade['exit_price'] - entry) * qty
    else:
        final_pnl = (entry - trade['exit_price']) * qty

    trade['pnl'] = round(final_pnl, 2)

    # Return balance + PnL
    if user:
        refund = (trade['entry_price'] * qty) + final_pnl
        user.tradingBalance += max(refund, 0.0)
        user.save()

    # Record Exit Order in DB
    exit_order = Order(
        userId=user,
        variety='NORMAL',
        tradingsymbol=trade['symbol'],
        symboltoken=trade['trade_plan'].get('symbol_token', '0'),
        transactiontype='SELL' if trade['transaction_type'] == 'BUY' else 'BUY',
        exchange='NSE',
        ordertype='MARKET',
        producttype='INTRADAY',
        price=trade['exit_price'],
        marketPriceAtOrder=trade['exit_price'],
        quantity=qty,
        filledShares=qty,
        unfilledShares=0,
        averagePrice=trade['exit_price'],
        orderstatus='complete',
        angelOrderId='AUTO-CLOSE-' + str(int(time.time() * 1000)),
        uniqueorderid='ACLOSE-UID-' + str(int(time.time() * 1000)),
        message=f"Auto Trade Closed ({reason}) at {trade['exit_price']} | P&L: ₹{trade['pnl']}",
        tag='ALGO_AUTO_SQUAREOFF'
    )
    exit_order.save()

    logger.success(f"🏁 AUTO-TRADE CLOSED: {trade['symbol']} @ {trade['exit_price']} | Reason: {reason} | P&L: ₹{trade['pnl']}")

    # Log the closed trade details to the CSV file
    log_trade_to_csv(trade)

    # Send Telegram notification for trade exit
    try:
        pnl = trade['pnl']
        pnl_pct = trade['pnl_pct']
        pnl_indicator = "🟢" if pnl >= 0 else "🔴"
        
        telegram_msg = (
            f"🏁 <b>ALGO TRADE CLOSED</b> 🏁\n\n"
            f"<b>Symbol:</b> {trade['symbol']}\n"
            f"<b>Direction:</b> {trade['signal_type'].upper()}\n"
            f"<b>Entry Price:</b> ₹{trade['entry_price']:.2f}\n"
            f"<b>Exit Price:</b> ₹{trade['exit_price']:.2f}\n"
            f"<b>Exit Reason:</b> {reason}\n\n"
            f"💰 <b>Profit/Loss:</b> {pnl_indicator} <b>₹{pnl:+.2f}</b> ({pnl_pct:+.2f}%)\n\n"
            f"<i>Time: {datetime.datetime.now().strftime('%Y-%m-%d %I:%M:%S %p')} IST</i>"
        )
        send_telegram_message(telegram_msg)
    except Exception as telegram_err:
        logger.error(f"Failed to send Telegram trade-closed notification: {telegram_err}")

    if socketio:
        socketio.emit('auto_trade_closed', trade)

    return trade
