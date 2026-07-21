from flask import Blueprint, request, jsonify, g
from models.order import Order
from middleware.auth_middleware import protect
from utils.logger import create_logger

logger = create_logger('PortfolioController')
portfolio_bp = Blueprint('portfolio', __name__)

@portfolio_bp.route('/holdings', methods=['GET'])
@protect
def get_holdings():
    try:
        user_id = g.user.id

        # Fetch ALL completed orders for user, oldest first
        completed_orders = Order.objects(
            userId=user_id,
            orderstatus='complete'
        ).order_by('createdAt')

        if len(completed_orders) == 0:
            return jsonify({
                'success': True,
                'count': 0,
                'holdings': [],
                'summary': {
                    'totalInvested': 0.0,
                    'totalRealizedPnl': 0.0,
                    'holdingsCount': 0
                }
            })

        symbol_map = {}

        for order in completed_orders:
            key = order.tradingsymbol
            if key not in symbol_map:
                symbol_map[key] = {
                    'tradingsymbol': order.tradingsymbol,
                    'symboltoken': order.symboltoken,
                    'exchange': order.exchange,
                    'producttype': order.producttype,
                    'buyLots': [],  # list of dict: {'qty': int, 'price': float}
                    'sellLots': [], # list of dict: {'qty': int, 'price': float}
                    'realizedPnl': 0.0,
                    'netQty': 0
                }

            pos = symbol_map[key]
            qty = order.filledShares or order.quantity or 0
            price = order.averagePrice or order.price or 0.0

            if order.transactiontype == 'BUY':
                pos['netQty'] += qty

                # If closing a short position
                if pos['sellLots']:
                    remaining_buy_qty = qty
                    while remaining_buy_qty > 0 and pos['sellLots']:
                        oldest_sell = pos['sellLots'][0]
                        if oldest_sell['qty'] <= remaining_buy_qty:
                            pos['realizedPnl'] += (oldest_sell['price'] - price) * oldest_sell['qty']
                            remaining_buy_qty -= oldest_sell['qty']
                            pos['sellLots'].pop(0)
                        else:
                            pos['realizedPnl'] += (oldest_sell['price'] - price) * remaining_buy_qty
                            oldest_sell['qty'] -= remaining_buy_qty
                            remaining_buy_qty = 0
                            
                    if remaining_buy_qty > 0:
                        pos['buyLots'].append({'qty': remaining_buy_qty, 'price': price})
                else:
                    pos['buyLots'].append({'qty': qty, 'price': price})

            elif order.transactiontype == 'SELL':
                pos['netQty'] -= qty

                # Match with buy lots (FIFO)
                if pos['buyLots']:
                    remaining_sell_qty = qty
                    while remaining_sell_qty > 0 and pos['buyLots']:
                        oldest_buy = pos['buyLots'][0]
                        if oldest_buy['qty'] <= remaining_sell_qty:
                            pos['realizedPnl'] += (price - oldest_buy['price']) * oldest_buy['qty']
                            remaining_sell_qty -= oldest_buy['qty']
                            pos['buyLots'].pop(0)
                        else:
                            pos['realizedPnl'] += (price - oldest_buy['price']) * remaining_sell_qty
                            oldest_buy['qty'] -= remaining_sell_qty
                            remaining_sell_qty = 0

                    if remaining_sell_qty > 0:
                        pos['sellLots'].append({'qty': remaining_sell_qty, 'price': price})
                else:
                    pos['sellLots'].append({'qty': qty, 'price': price})

        holdings = []
        total_invested = 0.0
        total_realized_pnl = 0.0

        for pos in symbol_map.values():
            total_realized_pnl += pos['realizedPnl']

            # Calculate current invested value from remaining buyLots
            current_invested = sum(lot['qty'] * lot['price'] for lot in pos['buyLots'])
            current_qty = sum(lot['qty'] for lot in pos['buyLots'])

            # Short quantities
            short_invested = sum(lot['qty'] * lot['price'] for lot in pos['sellLots'])
            short_qty = sum(lot['qty'] for lot in pos['sellLots'])

            if current_qty > 0:
                avg_buy_price = current_invested / current_qty
                total_invested += current_invested

                holdings.append({
                    'tradingsymbol': pos['tradingsymbol'],
                    'symboltoken': pos['symboltoken'],
                    'exchange': pos['exchange'],
                    'producttype': pos['producttype'],
                    'netQty': current_qty,
                    'avgBuyPrice': round(avg_buy_price, 2),
                    'investedValue': round(current_invested, 2),
                    'realizedPnl': round(pos['realizedPnl'], 2),
                    'ltp': None,
                    'unrealizedPnl': None
                })
            elif short_qty > 0:
                avg_short_price = short_invested / short_qty
                holdings.append({
                    'tradingsymbol': pos['tradingsymbol'],
                    'symboltoken': pos['symboltoken'],
                    'exchange': pos['exchange'],
                    'producttype': pos['producttype'],
                    'netQty': -short_qty,  # Negative for short
                    'avgBuyPrice': round(avg_short_price, 2),
                    'investedValue': round(short_invested, 2),
                    'realizedPnl': round(pos['realizedPnl'], 2),
                    'ltp': None,
                    'unrealizedPnl': None
                })

        # Sort: largest invested value first
        holdings.sort(key=lambda x: x['investedValue'], reverse=True)

        logger.success(f"Portfolio: {len(holdings)} holdings for user {user_id}")

        return jsonify({
            'success': True,
            'count': len(holdings),
            'holdings': holdings,
            'summary': {
                'totalInvested': round(total_invested, 2),
                'totalRealizedPnl': round(total_realized_pnl, 2),
                'holdingsCount': len(holdings)
            }
        })
    except Exception as error:
        logger.error(f"Get Holdings Error: {error}")
        return jsonify({
            'success': False,
            'message': 'Failed to fetch portfolio holdings',
            'error': str(error)
        }), 500

@portfolio_bp.route('/summary', methods=['GET'])
@protect
def get_portfolio_summary():
    try:
        user_id = g.user.id

        completed_orders = Order.objects(userId=user_id, orderstatus='complete').order_by('createdAt')

        symbol_map = {}
        total_orders = 0
        total_buy_value = 0.0
        total_sell_value = 0.0

        for order in completed_orders:
            total_orders += 1
            key = order.tradingsymbol
            
            qty = order.filledShares or order.quantity or 0
            price = order.averagePrice or order.price or 0.0
            order_val = float(qty) * float(price)
            
            if order.transactiontype == 'BUY':
                total_buy_value += order_val
            else:
                total_sell_value += order_val

            if key not in symbol_map:
                symbol_map[key] = {
                    'buyLots': [],
                    'sellLots': [],
                    'realizedPnl': 0.0,
                    'netQty': 0
                }

            pos = symbol_map[key]

            if order.transactiontype == 'BUY':
                pos['netQty'] += qty
                if pos['sellLots']:
                    remaining_buy_qty = qty
                    while remaining_buy_qty > 0 and pos['sellLots']:
                        oldest_sell = pos['sellLots'][0]
                        if oldest_sell['qty'] <= remaining_buy_qty:
                            pos['realizedPnl'] += (oldest_sell['price'] - price) * oldest_sell['qty']
                            remaining_buy_qty -= oldest_sell['qty']
                            pos['sellLots'].pop(0)
                        else:
                            pos['realizedPnl'] += (oldest_sell['price'] - price) * remaining_buy_qty
                            oldest_sell['qty'] -= remaining_buy_qty
                            remaining_buy_qty = 0
                    if remaining_buy_qty > 0:
                        pos['buyLots'].append({'qty': remaining_buy_qty, 'price': price})
                else:
                    pos['buyLots'].append({'qty': qty, 'price': price})
            else:
                pos['netQty'] -= qty
                if pos['buyLots']:
                    remaining_sell_qty = qty
                    while remaining_sell_qty > 0 and pos['buyLots']:
                        oldest_buy = pos['buyLots'][0]
                        if oldest_buy['qty'] <= remaining_sell_qty:
                            pos['realizedPnl'] += (price - oldest_buy['price']) * oldest_buy['qty']
                            remaining_sell_qty -= oldest_buy['qty']
                            pos['buyLots'].pop(0)
                        else:
                            pos['realizedPnl'] += (price - oldest_buy['price']) * remaining_sell_qty
                            oldest_buy['qty'] -= remaining_sell_qty
                            remaining_sell_qty = 0
                    if remaining_sell_qty > 0:
                        pos['sellLots'].append({'qty': remaining_sell_qty, 'price': price})
                else:
                    pos['sellLots'].append({'qty': qty, 'price': price})

        realized_pnl = 0.0
        net_invested = 0.0

        for pos in symbol_map.values():
            realized_pnl += pos['realizedPnl']
            for lot in pos['buyLots']:
                net_invested += lot['qty'] * lot['price']

        return jsonify({
            'success': True,
            'summary': {
                'totalBuyValue': round(total_buy_value, 2),
                'totalSellValue': round(total_sell_value, 2),
                'netInvested': round(max(net_invested, 0.0), 2),
                'realizedPnl': round(realized_pnl, 2),
                'totalOrders': total_orders,
                'uniqueSymbols': len(symbol_map)
            }
        })
    except Exception as error:
        logger.error(f"Get Portfolio Summary Error: {error}")
        return jsonify({
            'success': False,
            'message': 'Failed to fetch summary',
            'error': str(error)
        }), 500
