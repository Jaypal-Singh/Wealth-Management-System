"""
Auto-Trader Engine for Paper Trading.
Executes paper trades based on Phase 1 Strategy Signals, updates active trades with live tick prices,
trails stop losses phase-by-phase, and closes trades automatically on SL/TP hits.
Includes smart exit: time-based, momentum weakening, profit protection, and smart trailing.
"""
import time
import datetime
from models.order import Order
from models.user import User
from signals.trade_manager import generate_trade_plan, trail_stop_loss, normalize_signal_type, evaluate_dynamic_adjustments
from constants.trade_management import (
    STUCK_TRADE_MAX_MINUTES, STUCK_TRADE_PNL_THRESHOLD,
    BREAKEVEN_TRIGGER_PNL_PERCENT, SMART_TRAIL_ATR_MULTIPLIER, SL_MAX_PERCENT
)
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
# Signal cooldown tracker: { symbol: last_signal_timestamp }
signal_cooldown_map = {}


def initialize_auto_trader():
    """Load all active trades from MongoDB history collection at startup."""
    try:
        from models.trade_history import TradeHistory
        active_docs = TradeHistory.objects(status='active')
        for doc in active_docs:
            u_str = str(doc.userId.id)
            key = f"{u_str}_{doc.symbol}"
            trade_record = {
                'trade_id': doc.orderId,
                'user_id': u_str,
                'symbol': doc.symbol,
                'signal_type': doc.signal_type,
                'transaction_type': doc.transaction_type,
                'entry_price': doc.entry_price,
                'current_price': doc.current_price,
                'highest_price': doc.highest_price,
                'lowest_price': doc.lowest_price,
                'quantity': doc.quantity,
                'trade_plan': doc.trade_plan,
                'current_phase': doc.current_phase,
                'current_sl': doc.current_sl,
                'initial_sl': doc.initial_sl,
                'status': doc.status,
                'pnl': doc.pnl,
                'pnl_pct': doc.pnl_pct,
                'created_at': doc.createdAt.isoformat() if doc.createdAt else datetime.datetime.utcnow().isoformat(),
                'updated_at': doc.updatedAt.isoformat() if doc.updatedAt else datetime.datetime.utcnow().isoformat(),
                'timeframe': doc.timeframe
            }
            active_auto_trades[key] = trade_record
            if doc.symbol not in symbol_trades_map:
                symbol_trades_map[doc.symbol] = set()
            symbol_trades_map[doc.symbol].add(key)
        logger.info(f"Auto-Trader initialized with {len(active_auto_trades)} active trades from MongoDB history.")
    except Exception as e:
        logger.error(f"Failed to initialize active trades from DB: {e}")

# Run active trades recovery from DB on import
initialize_auto_trader()


def is_auto_trade_enabled(user_id):
    """Check if auto-trader is enabled for given user ID."""
    return auto_trade_enabled_map.get(str(user_id), True)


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


def check_signal_cooldown(symbol, cooldown_seconds=600):
    """
    Check if enough time has passed since last signal for this symbol.
    Returns True if trade is allowed, False if still in cooldown.
    """
    now = time.time()
    last_signal_time = signal_cooldown_map.get(symbol, 0)
    if now - last_signal_time < cooldown_seconds:
        remaining = int(cooldown_seconds - (now - last_signal_time))
        logger.info(f"Signal cooldown active for {symbol}: {remaining}s remaining")
        return False
    return True


def update_signal_cooldown(symbol):
    """Record that a signal was acted upon for cooldown tracking."""
    signal_cooldown_map[symbol] = time.time()


def evaluate_and_trigger_auto_trade(user_id, symbol, signal_result, current_price, socketio=None):
    """
    Check if signal justifies opening a paper trade automatically.
    Called when signal_engine produces a valid 'bullish' or 'bearish' signal.
    Supports signals evaluated on 1m and 5m timeframes.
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

    # Signal cooldown check (minimum 10 min = 600s between trades on same symbol)
    if not check_signal_cooldown(symbol, cooldown_seconds=600):
        return None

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

    # Extract ATR, ADX, Market Trend from signal metadata
    # Primary: from active_result.underlying.market_state (dual timeframe mode)
    active_result = signal_result.get('active_result', signal_result)
    if isinstance(active_result, dict):
        market_state = active_result.get('underlying', {}).get('market_state', {})
    else:
        market_state = {}

    atr = market_state.get('atr')
    adx = market_state.get('adx')
    market_trend = market_state.get('trend_state') or market_state.get('market_trend')

    # Fallback to top-level indicators
    if not atr:
        indicators = signal_result.get('indicators', {})
        atr = indicators.get('atr')
    if not adx:
        indicators = signal_result.get('indicators', {})
        adx = indicators.get('adx')

    # STRICT: If ATR is unavailable or zero, DO NOT trade
    if not atr or float(atr) <= 0:
        logger.error(f"Auto-Trader: ATR unavailable for {symbol}. Cannot trade without valid ATR.")
        return None

    atr = float(atr)
    adx = float(adx) if adx else 25.0
    market_trend = market_trend or 'weak_trend'
    
    # ATR sanity check: must be reasonable for an index
    max_atr = trade_price * 0.005  # 0.5% of price
    if atr > max_atr:
        logger.warn(f"Auto-Trader: ATR {atr:.2f} exceeds sanity max {max_atr:.2f} for {symbol}. Capping.")
        atr = max_atr

    candles = signal_result.get('raw_candles', [])

    # Generate 3-phase trade plan (now with proper signal normalization + sanity)
    trade_plan = generate_trade_plan(signal_type, trade_price, atr, adx, market_trend, candles)
    if not trade_plan:
        logger.warn(f"Auto-Trader: Trade plan generation failed for {symbol} (likely sanity check)")
        return None

    # Final SL sanity guard: reject if SL is absurdly far
    initial_sl = trade_plan['stop_loss']['initial']
    sl_distance = abs(trade_price - initial_sl)
    max_sl = trade_price * SL_MAX_PERCENT  # 1.5% max
    if sl_distance > max_sl:
        logger.error(f"Auto-Trader: SL distance {sl_distance:.2f} > max {max_sl:.2f}. Rejecting trade.")
        return None

    transaction_type = 'BUY' if signal_type == 'bullish' else 'SELL'
    
    # Save base order to database (using CARRYFORWARD for swing trading as requested)
    order = Order(
        userId=user,
        variety='NORMAL',
        tradingsymbol=symbol,
        symboltoken=signal_result.get('symbol_token', '0'),
        transactiontype=transaction_type,
        exchange='NSE',
        ordertype='MARKET',
        producttype='CARRYFORWARD',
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

    active_timeframe = signal_result.get('active_timeframe') or signal_result.get('interval') or 'FIVE_MINUTE'

    # Save to MongoDB history collection
    try:
        from models.trade_history import TradeHistory
        trade_doc = TradeHistory(
            userId=user,
            orderId=str(order.id),
            symbol=symbol,
            signal_type=signal_type,
            transaction_type=transaction_type,
            entry_price=trade_price,
            current_price=trade_price,
            highest_price=trade_price,
            lowest_price=trade_price,
            quantity=quantity,
            trade_plan=trade_plan,
            current_phase=0,
            current_sl=trade_plan['stop_loss']['initial'],
            initial_sl=trade_plan['stop_loss']['initial'],
            status='active',
            timeframe=active_timeframe
        )
        trade_doc.save()
        logger.info(f"Saved active trade {symbol} to history database collection.")
    except Exception as db_err:
        logger.error(f"Failed to save TradeHistory record: {db_err}")

    # Create active trade dict
    trade_record = {
        'trade_id': str(order.id),
        'user_id': u_str,
        'symbol': symbol,
        'signal_type': signal_type,
        'transaction_type': transaction_type,
        'entry_price': trade_price,
        'current_price': trade_price,
        'highest_price': trade_price,   # Track highest price since entry for smart trailing
        'lowest_price': trade_price,    # Track lowest price since entry for smart trailing
        'quantity': quantity,
        'trade_plan': trade_plan,
        'current_phase': 0,
        'current_sl': trade_plan['stop_loss']['initial'],
        'initial_sl': trade_plan['stop_loss']['initial'],
        'status': 'active',
        'pnl': 0.0,
        'pnl_pct': 0.0,
        'breakeven_activated': False,    # True once profit protection kicks in
        'created_at': datetime.datetime.utcnow().isoformat(),
        'updated_at': datetime.datetime.utcnow().isoformat(),
        'timeframe': active_timeframe
    }

    active_auto_trades[key] = trade_record
    if symbol not in symbol_trades_map:
        symbol_trades_map[symbol] = set()
    symbol_trades_map[symbol].add(key)

    # Record signal cooldown
    update_signal_cooldown(symbol)

    logger.success(f"🚀 AUTO-TRADE OPENED: {signal_type.upper()} {symbol} @ {trade_price} | SL: {trade_record['current_sl']} ({sl_distance:.1f} pts)")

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
            f"<b>Stop Loss:</b> ₹{trade_record['current_sl']:.2f} ({sl_distance:.1f} pts)\n\n"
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
    Updates P&L, checks TP targets phase progression, trails Stop Loss, handles auto square-off,
    and applies smart exit logic (time-based, profit protection, momentum weakening).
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

        # Track highest/lowest price since entry for smart trailing
        if signal_type == 'bullish':
            trade['highest_price'] = max(trade.get('highest_price', entry), price)
        else:
            trade['lowest_price'] = min(trade.get('lowest_price', entry), price)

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
        # 0. SMART EXIT: Profit Protection — Move SL to breakeven early
        # ---------------------------------------------------------------------
        if not trade.get('breakeven_activated', False) and pnl_pct > (BREAKEVEN_TRIGGER_PNL_PERCENT * 100):
            trade['current_sl'] = entry
            trade['breakeven_activated'] = True
            trade_plan['stop_loss']['current'] = entry
            logger.info(f"🛡️ PROFIT PROTECTION: {symbol} SL moved to breakeven @ {entry:.2f} (PnL: {pnl_pct:.2f}%)")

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
            
            # Standard trailing SL logic based on new phase
            sig = normalize_signal_type(signal_type) or 'BUY'
            new_sl = trail_stop_loss(new_phase, entry, targets, atr, sig)
            
            # Smart trailing: Also consider highest/lowest price based trail
            if new_phase >= 1:
                if signal_type == 'bullish':
                    smart_sl = trade.get('highest_price', price) - (atr * SMART_TRAIL_ATR_MULTIPLIER)
                    new_sl = max(new_sl, smart_sl)  # Use the tighter (higher) SL
                else:
                    smart_sl = trade.get('lowest_price', price) + (atr * SMART_TRAIL_ATR_MULTIPLIER)
                    new_sl = min(new_sl, smart_sl)  # Use the tighter (lower) SL
            
            trade['current_sl'] = round(new_sl, 2)
            trade_plan['stop_loss']['current'] = round(new_sl, 2)
            trade_plan['stop_loss']['phase'] = new_phase
            logger.info(f"🛡️ Auto-Trade {symbol}: SL Trailed to {new_sl:.2f} (Phase {new_phase})")

        # ---------------------------------------------------------------------
        # 2. Smart Trailing on Every Tick (after TP1 is hit)
        # ---------------------------------------------------------------------
        elif current_phase >= 1 and new_phase == current_phase:
            # Keep trailing even between TP phases
            if signal_type == 'bullish':
                smart_sl = trade.get('highest_price', price) - (atr * SMART_TRAIL_ATR_MULTIPLIER)
                if smart_sl > trade['current_sl']:
                    trade['current_sl'] = round(smart_sl, 2)
                    trade_plan['stop_loss']['current'] = round(smart_sl, 2)
            else:
                smart_sl = trade.get('lowest_price', price) + (atr * SMART_TRAIL_ATR_MULTIPLIER)
                if smart_sl < trade['current_sl']:
                    trade['current_sl'] = round(smart_sl, 2)
                    trade_plan['stop_loss']['current'] = round(smart_sl, 2)

        # ---------------------------------------------------------------------
        # 3. Check Exit Conditions (Stop Loss, Final TP, or Time-based)
        # ---------------------------------------------------------------------
        current_sl = trade['current_sl']
        sl_hit = (price <= current_sl) if signal_type == 'bullish' else (price >= current_sl)
        final_tp_hit = targets[-1]['hit'] if targets else False

        # Time-based exit: if trade is stuck with tiny PnL for too long
        time_based_exit = False
        try:
            created_at = datetime.datetime.fromisoformat(trade['created_at'])
            elapsed_minutes = (datetime.datetime.utcnow() - created_at).total_seconds() / 60
            if elapsed_minutes > STUCK_TRADE_MAX_MINUTES and abs(pnl_pct / 100) < STUCK_TRADE_PNL_THRESHOLD:
                time_based_exit = True
                logger.info(f"⏰ Auto-Trade {symbol}: Stuck for {elapsed_minutes:.0f} min with {pnl_pct:.2f}% PnL. Time-based exit.")
        except Exception:
            pass

        if sl_hit or final_tp_hit or time_based_exit:
            if final_tp_hit:
                exit_reason = f"TARGET_{len(targets)}_REACHED"
            elif time_based_exit:
                exit_reason = "TIME_BASED_EXIT"
            elif current_sl == entry:
                exit_reason = "STOPPED_AT_BREAKEVEN"
            elif current_phase >= 1:
                # Check if current_sl locks in profit
                is_profitable = (current_sl > entry) if signal_type == 'bullish' else (current_sl < entry)
                exit_reason = "STOPPED_IN_PROFIT" if is_profitable else "STOPPED_AT_BREAKEVEN"
            else:
                exit_reason = "STOP_LOSS_HIT"
            close_auto_trade(key, price, reason=exit_reason, socketio=socketio)
        else:
            # Update database record
            try:
                from models.trade_history import TradeHistory
                TradeHistory.objects(orderId=trade['trade_id']).update_one(
                    set__current_price=price,
                    set__highest_price=trade['highest_price'],
                    set__lowest_price=trade['lowest_price'],
                    set__current_phase=trade['current_phase'],
                    set__current_sl=trade['current_sl'],
                    set__pnl=trade['pnl'],
                    set__pnl_pct=trade['pnl_pct'],
                    set__trade_plan=trade_plan
                )
            except Exception as db_err:
                logger.error(f"Failed to update TradeHistory in DB: {db_err}")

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
    trade['pnl_pct'] = round((final_pnl / (entry * qty)) * 100, 2) if entry > 0 else 0.0

    # Return balance + PnL
    if user:
        refund = (trade['entry_price'] * qty) + final_pnl
        user.tradingBalance += max(refund, 0.0)
        user.save()

    # Record Exit Order in DB (CARRYFORWARD for swing trading as requested)
    exit_order = Order(
        userId=user,
        variety='NORMAL',
        tradingsymbol=trade['symbol'],
        symboltoken=trade['trade_plan'].get('symbol_token', '0'),
        transactiontype='SELL' if trade['transaction_type'] == 'BUY' else 'BUY',
        exchange='NSE',
        ordertype='MARKET',
        producttype='CARRYFORWARD',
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

    # Update database record status to complete
    try:
        from models.trade_history import TradeHistory
        TradeHistory.objects(orderId=trade['trade_id']).update_one(
            set__status='complete',
            set__exit_price=trade['exit_price'],
            set__exit_reason=reason,
            set__pnl=trade['pnl'],
            set__pnl_pct=trade['pnl_pct']
        )
        logger.info(f"Updated TradeHistory record status for {trade['symbol']} to complete.")
    except Exception as db_err:
        logger.error(f"Failed to update TradeHistory record in close: {db_err}")

    logger.success(f"🏁 AUTO-TRADE CLOSED: {trade['symbol']} @ {trade['exit_price']} | Reason: {reason} | P&L: ₹{trade['pnl']} ({trade['pnl_pct']:+.2f}%)")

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
