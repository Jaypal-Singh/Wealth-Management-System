from flask import Blueprint, request, jsonify, g
from middleware.auth_middleware import protect
from signals.signal_engine import run_phase1_engine, run_dual_timeframe_engine
from signals.auto_trader import (
    set_auto_trade_enabled, is_auto_trade_enabled,
    get_all_active_trades, evaluate_and_trigger_auto_trade, close_auto_trade
)
import traceback

strategy_bp = Blueprint('strategy', __name__)

@strategy_bp.route('/signal', methods=['GET'])
@protect
def get_phase1_signal():
    try:
        name = request.args.get('name')
        expirydate = request.args.get('expirydate')
        interval = request.args.get('interval')
        use_dual = request.args.get('dual', 'true').lower() == 'true'

        if not name or not expirydate:
            return jsonify({'success': False, 'message': 'name and expirydate are required parameters'}), 400

        if use_dual and not interval:
            dual_result = run_dual_timeframe_engine(name, expirydate)
            result = dual_result.get('active_result') or {}
            result['signal_1m'] = dual_result.get('signal_1m')
            result['signal_5m'] = dual_result.get('signal_5m')
            result['active_timeframe'] = dual_result.get('active_timeframe')
        else:
            req_interval = interval or 'FIVE_MINUTE'
            result = run_phase1_engine(name, expirydate, req_interval)

        if not result or not result.get('success'):
            return jsonify(result or {'success': False, 'message': 'Failed to calculate signal'}), 400

        # Auto-Trader Evaluation across 1m & 5m signals
        user_id = str(g.user.id)
        current_price = result.get('underlying', {}).get('spot') or result.get('spot_price') or result.get('latest_close') or 0.0
        active_trade = None

        if is_auto_trade_enabled(user_id) and current_price > 0:
            active_trade = evaluate_and_trigger_auto_trade(
                user_id=user_id,
                symbol=name,
                signal_result=result,
                current_price=current_price
            )

        result['auto_trade_active'] = is_auto_trade_enabled(user_id)
        result['active_trade'] = active_trade or get_all_active_trades(user_id).get(f"{user_id}_{name}")

        return jsonify(result), 200
    except Exception as e:
        print("Error in strategy/signal route:", e)
        traceback.print_exc()
        return jsonify({'success': False, 'message': 'Internal Server Error', 'error': str(e)}), 500


@strategy_bp.route('/auto-trade/toggle', methods=['POST'])
@protect
def toggle_auto_trade():
    try:
        data = request.get_json() or {}
        enabled = data.get('enabled', False)
        user_id = str(g.user.id)
        
        status = set_auto_trade_enabled(user_id, enabled)
        
        return jsonify({
            'success': True,
            'auto_trade_enabled': status,
            'message': f"Algo Auto-Trader {'ENABLED' if status else 'DISABLED'}"
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'message': 'Failed to toggle auto-trader', 'error': str(e)}), 500


@strategy_bp.route('/auto-trade/status', methods=['GET'])
@protect
def auto_trade_status():
    try:
        user_id = str(g.user.id)
        enabled = is_auto_trade_enabled(user_id)
        active_trades = list(get_all_active_trades(user_id).values())

        return jsonify({
            'success': True,
            'auto_trade_enabled': enabled,
            'active_trades': active_trades
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'message': 'Failed to fetch auto-trade status', 'error': str(e)}), 500


@strategy_bp.route('/auto-trade/close', methods=['POST'])
@protect
def manual_close_trade():
    try:
        data = request.get_json() or {}
        symbol = data.get('symbol', 'NIFTY')
        user_id = str(g.user.id)
        key = f"{user_id}_{symbol}"
        
        active_trades = get_all_active_trades(user_id)
        trade = active_trades.get(key)
        if not trade:
            return jsonify({'success': False, 'message': f'No active auto-trade found for {symbol}'}), 404

        exit_price = data.get('price') or trade.get('current_price') or trade.get('entry_price')
        closed_trade = close_auto_trade(key, exit_price, reason="MANUAL_USER_EXIT")

        return jsonify({
            'success': True,
            'message': f'Auto-trade for {symbol} closed successfully',
            'trade': closed_trade
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'message': 'Failed to close trade', 'error': str(e)}), 500


@strategy_bp.route('/history', methods=['GET'])
@protect
def get_trade_history():
    try:
        from models.trade_history import TradeHistory
        user_id = g.user.id
        # Return all trades (both active and completed) ordered by date
        trades = TradeHistory.objects(userId=user_id).order_by('-createdAt')
        
        serialized_trades = []
        for t in trades:
            serialized_trades.append({
                'id': str(t.id),
                'symbol': t.symbol,
                'signal_type': t.signal_type,
                'transaction_type': t.transaction_type,
                'entry_price': t.entry_price,
                'current_price': t.current_price,
                'highest_price': t.highest_price,
                'lowest_price': t.lowest_price,
                'quantity': t.quantity,
                'trade_plan': t.trade_plan,
                'current_phase': t.current_phase,
                'current_sl': t.current_sl,
                'initial_sl': t.initial_sl,
                'status': t.status,
                'pnl': t.pnl,
                'pnl_pct': t.pnl_pct,
                'exit_price': t.exit_price,
                'exit_reason': t.exit_reason,
                'timeframe': t.timeframe,
                'created_at': t.createdAt.isoformat() if t.createdAt else None,
                'updated_at': t.updatedAt.isoformat() if t.updatedAt else None
            })
            
        return jsonify({
            'success': True,
            'history': serialized_trades
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'message': 'Failed to fetch trade history', 'error': str(e)}), 500
