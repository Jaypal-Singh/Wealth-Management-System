from flask import Blueprint, request, jsonify, g
import time
from models.order import Order
from models.user import User
from utils.market_hours import is_market_open
from middleware.auth_middleware import protect
from utils.logger import create_logger

logger = create_logger('OrderController')
order_bp = Blueprint('order', __name__)

def serialize_order(order):
    return {
        '_id': str(order.id),
        'userId': str(order.userId.id) if hasattr(order.userId, 'id') else str(order.userId),
        'variety': order.variety,
        'tradingsymbol': order.tradingsymbol,
        'symboltoken': order.symboltoken,
        'transactiontype': order.transactiontype,
        'exchange': order.exchange,
        'ordertype': order.ordertype,
        'producttype': order.producttype,
        'price': order.price,
        'marketPriceAtOrder': order.marketPriceAtOrder,
        'quantity': order.quantity,
        'squareoff': order.squareoff,
        'stoploss': order.stoploss,
        'trailingstoploss': order.trailingstoploss,
        'triggerprice': order.triggerprice,
        'angelOrderId': order.angelOrderId,
        'message': order.message,
        'tag': order.tag,
        'averagePrice': order.averagePrice,
        'filledShares': order.filledShares,
        'unfilledShares': order.unfilledShares,
        'orderstatus': order.orderstatus,
        'uniqueorderid': order.uniqueorderid,
        'updateTime': order.updateTime,
        'exchtime': order.exchtime,
        'exchorderupdatetime': order.exchorderupdatetime,
        'createdAt': order.createdAt.isoformat() if order.createdAt else None,
        'updatedAt': order.updatedAt.isoformat() if order.updatedAt else None
    }

@order_bp.route('/placeOrder', methods=['POST'])
@protect
def place_order():
    try:
        data = request.get_json() or {}
        variety = data.get('variety', 'NORMAL')
        tradingsymbol = data.get('tradingsymbol')
        symboltoken = data.get('symboltoken')
        transactiontype = data.get('transactiontype')
        exchange = data.get('exchange')
        ordertype = data.get('ordertype')
        producttype = data.get('producttype')
        
        price = data.get('price')
        market_price = data.get('marketPrice')
        quantity = data.get('quantity')
        
        squareoff = data.get('squareoff', 0.0)
        stoploss = data.get('stoploss', 0.0)
        trailingstoploss = data.get('trailingstoploss', 0.0)
        triggerprice = data.get('triggerprice', 0.0)
        tag = data.get('tag')

        if not tradingsymbol or not symboltoken or not transactiontype or not exchange or not ordertype or not producttype or not quantity:
            return jsonify({'success': False, 'message': 'Missing required order fields'}), 400

        if price is None:
            return jsonify({'success': False, 'message': 'Missing price field'}), 400

        user_id = g.user.id
        user = User.objects(id=user_id).first()
        if not user:
            return jsonify({'success': False, 'message': 'User not found'}), 404

        # Verify balance
        if user.tradingBalance <= 0:
            # Bypass balance check for Equity Sell orders
            if not (transactiontype == 'SELL' and exchange in ['NSE', 'BSE']):
                return jsonify({
                    'success': False,
                    'message': 'Trading balance is zero or negative. Cannot place orders.'
                }), 400

        estimated_cost = float(market_price or price or 0.0) * float(quantity)

        if transactiontype == 'BUY' and estimated_cost > user.tradingBalance:
            return jsonify({
                'success': False,
                'message': f"Insufficient trading balance. Order cost: {estimated_cost}, Available balance: {user.tradingBalance}"
            }), 400

        # Sell Holdings check
        if transactiontype == 'SELL' and exchange in ['NSE', 'BSE']:
            completed_orders = Order.objects(userId=user_id, tradingsymbol=tradingsymbol, orderstatus='complete')
            net_qty = 0
            for order in completed_orders:
                qty = order.filledShares or order.quantity
                if order.transactiontype == 'BUY':
                    net_qty += qty
                else:
                    net_qty -= qty
            
            if net_qty < int(quantity):
                return jsonify({
                    'success': False,
                    'message': "You Don't have enough holdings to sell"
                }), 400

        new_order = Order(
            userId=user,
            variety=variety,
            tradingsymbol=tradingsymbol,
            symboltoken=symboltoken,
            transactiontype=transactiontype,
            exchange=exchange,
            ordertype=ordertype,
            producttype=producttype,
            price=float(price),
            marketPriceAtOrder=float(market_price or price or 0.0),
            quantity=int(quantity),
            squareoff=float(squareoff),
            stoploss=float(stoploss),
            trailingstoploss=float(trailingstoploss),
            triggerprice=float(triggerprice),
            tag=tag
        )

        # Market Hours Check
        market_open = is_market_open()
        if not market_open:
            new_order.orderstatus = 'pending'
            new_order.message = 'Market Closed - Order Pending'

            if transactiontype == 'BUY':
                user.tradingBalance -= estimated_cost
                user.save()

            new_order.save()
            logger.info(f"Order created (Market Closed): {new_order.id}")

            return jsonify({
                'success': True,
                'message': 'Market is closed. Your order has been placed as PENDING.',
                'data': {
                    'orderId': str(new_order.id),
                    'status': 'pending',
                    'tradingBalance': user.tradingBalance
                }
            }), 200

        new_order.save()
        logger.info(f"Order created: {new_order.id}")

        # Simulate Angel One paper-trading execution
        mock_response = {
            'status': True,
            'message': 'SUCCESS',
            'data': {
                'orderid': 'PAPER-' + str(int(time.time() * 1000)),
                'uniqueorderid': 'UID-' + str(int(time.time() * 1000)),
                'script': tradingsymbol
            }
        }

        if mock_response['status'] and mock_response.get('data') and mock_response['data'].get('orderid'):
            new_order.angelOrderId = mock_response['data']['orderid']
            new_order.uniqueorderid = mock_response['data']['uniqueorderid']

            if ordertype == 'LIMIT':
                new_order.orderstatus = 'pending'
                new_order.averagePrice = float(price)
                new_order.message = 'Order Placed (Pending)'

                if transactiontype == 'BUY':
                    user.tradingBalance -= estimated_cost
                    user.save()
            else:
                execution_price = float(market_price or price or 0.0)
                new_order.orderstatus = 'complete'
                new_order.averagePrice = execution_price
                new_order.filledShares = int(quantity)
                new_order.unfilledShares = 0
                new_order.message = 'Order Executed'

                if transactiontype == 'BUY':
                    user.tradingBalance -= execution_price * int(quantity)
                elif transactiontype == 'SELL':
                    user.tradingBalance += execution_price * int(quantity)
                user.save()

                # Auto-place child STOPLOSS / SQUAREOFF order
                child_orders = []

                if stoploss and float(stoploss) > 0:
                    child_orders.append(Order(
                        userId=user,
                        variety='STOPLOSS',
                        tradingsymbol=tradingsymbol,
                        symboltoken=symboltoken,
                        transactiontype='SELL' if transactiontype == 'BUY' else 'BUY',
                        exchange=exchange,
                        ordertype='STOPLOSS_MARKET',
                        producttype=producttype,
                        price=0.0,
                        triggerprice=float(stoploss),
                        quantity=int(quantity),
                        angelOrderId='CHILD-SL-' + str(int(time.time() * 1000)),
                        uniqueorderid='C-UID-' + str(int(time.time() * 1000)),
                        message='Auto-placed Stop Loss child order',
                        orderstatus='pending',
                        tag='AUTO_STOPLOSS'
                    ))

                if squareoff and float(squareoff) > 0:
                    child_orders.append(Order(
                        userId=user,
                        variety='NORMAL',
                        tradingsymbol=tradingsymbol,
                        symboltoken=symboltoken,
                        transactiontype='SELL' if transactiontype == 'BUY' else 'BUY',
                        exchange=exchange,
                        ordertype='LIMIT',
                        producttype=producttype,
                        price=float(squareoff),
                        quantity=int(quantity),
                        angelOrderId='CHILD-SQ-' + str(int(time.time() * 1000)),
                        uniqueorderid='C-UID-' + str(int(time.time() * 1000) + 1),
                        message='Auto-placed Target SquareOff child order',
                        orderstatus='pending',
                        tag='AUTO_SQUAREOFF'
                    ))

                if child_orders:
                    try:
                        Order.objects.insert(child_orders)
                        logger.info(f"Placed {len(child_orders)} child trigger orders for base order {new_order.id}")
                    except Exception as child_err:
                        logger.error(f"Failed to log child orders: {child_err}")

            new_order.save()

            return jsonify({
                'success': True,
                'message': new_order.message,
                'data': {
                    'orderId': str(new_order.id),
                    'angelOrderId': new_order.angelOrderId,
                    'script': tradingsymbol,
                    'status': new_order.orderstatus,
                    'tradingBalance': user.tradingBalance
                }
            })
        else:
            new_order.message = mock_response.get('message') or 'Unknown error from Angel One'
            new_order.orderstatus = 'rejected'
            new_order.save()

            return jsonify({
                'success': False,
                'message': new_order.message
            }), 400
    except Exception as e:
        logger.error(f"Place Order Controller Error: {e}")
        return jsonify({'success': False, 'message': 'Internal Server Error', 'error': str(e)}), 500

@order_bp.route('/history', methods=['GET'])
@protect
def get_order_history():
    try:
        user_id = g.user.id
        orders = Order.objects(userId=user_id).order_by('-createdAt')

        return jsonify({
            'success': True,
            'count': len(orders),
            'data': [serialize_order(o) for o in orders]
        })
    except Exception as error:
        logger.error(f"Get Order History Error: {error}")
        return jsonify({'success': False, 'message': 'Failed to fetch order history', 'error': str(error)}), 500

@order_bp.route('/cancel', methods=['POST'])
@protect
def cancel_order():
    try:
        data = request.get_json() or {}
        order_id = data.get('orderId')
        user_id = g.user.id

        if not order_id:
            return jsonify({'success': False, 'message': 'Order ID is required'}), 400

        order = Order.objects(id=order_id, userId=user_id).first()
        if not order:
            return jsonify({'success': False, 'message': 'Order not found'}), 404

        if order.orderstatus in ['complete', 'rejected', 'cancelled']:
            return jsonify({'success': False, 'message': 'Cannot cancel a completed or rejected order'}), 400

        refund_user = None
        if order.orderstatus == 'pending' and order.transactiontype == 'BUY':
            refund_user = User.objects(id=user_id).first()
            if refund_user:
                refund = float(order.price or order.marketPriceAtOrder or 0.0) * float(order.quantity)
                refund_user.tradingBalance += refund
                refund_user.save()

        order.orderstatus = 'cancelled'
        order.message = 'Order Cancelled by User'
        order.save()

        return jsonify({
            'success': True,
            'message': 'Order Cancelled Successfully',
            'data': {
                'orderId': str(order.id),
                'status': order.orderstatus,
                'tradingBalance': refund_user.tradingBalance if refund_user else None
            }
        })
    except Exception as error:
        logger.error(f"Cancel Order Error: {error}")
        return jsonify({'success': False, 'message': 'Failed to cancel order', 'error': str(error)}), 500

@order_bp.route('/modify', methods=['POST'])
@protect
def modify_order():
    try:
        data = request.get_json() or {}
        order_id = data.get('orderId')
        price = data.get('price')
        quantity = data.get('quantity')
        ordertype = data.get('ordertype')
        user_id = g.user.id

        if not order_id:
            return jsonify({'success': False, 'message': 'Order ID is required'}), 400

        order = Order.objects(id=order_id, userId=user_id).first()
        if not order:
            return jsonify({'success': False, 'message': 'Order not found'}), 404

        if order.orderstatus in ['complete', 'rejected', 'cancelled']:
            return jsonify({'success': False, 'message': 'Cannot modify a completed or rejected order'}), 400

        if price is not None:
            order.price = float(price)
        if quantity is not None:
            order.quantity = int(quantity)
            order.unfilledShares = int(quantity) - (order.filledShares or 0)
        if ordertype is not None:
            order.ordertype = ordertype

        order.message = 'Order Modified'
        order.save()

        return jsonify({
            'success': True,
            'message': 'Order Modified Successfully',
            'data': serialize_order(order)
        })
    except Exception as error:
        logger.error(f"Modify Order Error: {error}")
        return jsonify({'success': False, 'message': 'Failed to modify order', 'error': str(error)}), 500
