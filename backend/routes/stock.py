from flask import Blueprint, request, jsonify
from services.angel_one_rest_api import rest_api
from middleware.auth_middleware import protect

stock_bp = Blueprint('stock', __name__)

@stock_bp.route('/candle', methods=['POST'])
@protect
def get_candle_data_route():
    try:
        data = request.get_json() or {}
        exchange = data.get('exchange') or 'NSE'
        symboltoken = data.get('symboltoken')
        interval = data.get('interval')
        fromdate = data.get('fromdate')
        todate = data.get('todate')

        if not symboltoken or not interval or not fromdate or not todate:
            return jsonify({'message': 'Missing required parameters'}), 400

        params = {
            'exchange': exchange,
            'symboltoken': symboltoken,
            'interval': interval,
            'fromdate': fromdate,
            'todate': todate
        }
        print(f"[getCandleData] Requesting: {params}")

        candle_data = rest_api.get_candle_data(params)
        print(f"[getCandleData] Response length: {len(candle_data) if candle_data else 'null/empty'}")

        return jsonify(candle_data)
    except Exception as error:
        print('Error fetching candle data:', error)
        return jsonify({'message': 'Failed to fetch candle data', 'error': str(error)}), 500
