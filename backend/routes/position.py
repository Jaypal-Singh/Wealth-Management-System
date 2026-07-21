from flask import Blueprint, request, jsonify, g
from models.order import Order
from middleware.auth_middleware import protect
from utils.logger import create_logger

logger = create_logger('PositionController')
position_bp = Blueprint('position', __name__)

@position_bp.route('/', methods=['GET'])
@protect
def get_positions():
    try:
        # Support both g.user and query param (fallback)
        user_id = g.user.id
        
        # Fetch all completed orders for this user
        completed_orders = Order.objects(
            userId=user_id,
            orderstatus='complete'
        ).order_by('-createdAt')

        if len(completed_orders) == 0:
            return jsonify({
                'success': True,
                'count': 0,
                'data': []
            })

        # Group orders by tradingsymbol
        position_map = {}

        for order in completed_orders:
            key = order.tradingsymbol
            
            if key not in position_map:
                position_map[key] = {
                    'tradingsymbol': order.tradingsymbol,
                    'symboltoken': order.symboltoken,
                    'exchange': order.exchange,
                    'producttype': order.producttype,
                    'buyQty': 0,
                    'sellQty': 0,
                    'buyValue': 0.0,
                    'sellValue': 0.0,
                    'orders': []
                }
                
            pos = position_map[key]
            qty = order.filledShares or order.quantity or 0
            avg_price = order.averagePrice or order.price or 0.0
            
            if order.transactiontype == 'BUY':
                pos['buyQty'] += qty
                pos['buyValue'] += float(qty * avg_price)
            else:
                pos['sellQty'] += qty
                pos['sellValue'] += float(qty * avg_price)
                
            pos['orders'].append({
                'orderId': str(order.id),
                'type': order.transactiontype,
                'qty': qty,
                'price': avg_price,
                'time': order.createdAt.isoformat() if order.createdAt else None
            })

        # Build final positions array
        positions = []
        for pos in position_map.values():
            net_qty = pos['buyQty'] - pos['sellQty']
            avg_buy_price = pos['buyValue'] / pos['buyQty'] if pos['buyQty'] > 0 else 0.0
            avg_sell_price = pos['sellValue'] / pos['sellQty'] if pos['sellQty'] > 0 else 0.0
            
            matched_qty = min(pos['buyQty'], pos['sellQty'])
            realized_pnl = (avg_sell_price - avg_buy_price) * matched_qty if matched_qty > 0 else 0.0
            
            positions.append({
                'tradingsymbol': pos['tradingsymbol'],
                'symboltoken': pos['symboltoken'],
                'exchange': pos['exchange'],
                'producttype': pos['producttype'],
                'transactiontype': 'BUY' if net_qty >= 0 else 'SELL',
                'netQty': abs(net_qty),
                'buyQty': pos['buyQty'],
                'sellQty': pos['sellQty'],
                'avgPrice': avg_buy_price,
                'avgSellPrice': avg_sell_price,
                'realizedPnl': realized_pnl,
                'buyValue': pos['buyValue'],
                'sellValue': pos['sellValue'],
                'orders': pos['orders']
            })

        return jsonify({
            'success': True,
            'count': len(positions),
            'data': positions
        })

    except Exception as error:
        logger.error(f"Get Positions Error: {error}")
        return jsonify({
            'success': False,
            'message': 'Failed to fetch positions',
            'error': str(error)
        }), 500
