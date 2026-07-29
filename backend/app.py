from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_socketio import SocketIO, emit
from dotenv import load_dotenv
import os
import sys
import time

# Load env variables
load_dotenv()

# Initialize Flask App
app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})

# Initialize SocketIO with fallback origins
frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173")
socketio = SocketIO(
    app, 
    cors_allowed_origins="*",
    async_mode='threading'
)

# Connect to DB
from config.db import connect_db
connect_db()

# Set socketio reference in WebSocketManager
from services.websocket_manager import ws_manager
ws_manager.set_socketio(socketio)

# Register Blueprints
from routes.auth import auth_bp
from routes.angel import angel_bp
from routes.watchlist import watchlist_bp
from routes.stock import stock_bp
from routes.order import order_bp
from routes.position import position_bp
from routes.option_chain import option_chain_bp
from routes.portfolio import portfolio_bp
from routes.strategy import strategy_bp

app.register_blueprint(auth_bp, url_prefix='/api/auth')
app.register_blueprint(angel_bp, url_prefix='/api/angel')
app.register_blueprint(watchlist_bp, url_prefix='/api/watchlist')
app.register_blueprint(stock_bp, url_prefix='/api/stock')
app.register_blueprint(order_bp, url_prefix='/api/order')
app.register_blueprint(position_bp, url_prefix='/api/position')
app.register_blueprint(option_chain_bp, url_prefix='/api/option-chain')
app.register_blueprint(portfolio_bp, url_prefix='/api/portfolio')
app.register_blueprint(strategy_bp, url_prefix='/api/strategy')

@app.route('/')
@app.route('/health')
@app.route('/api/health')
def home():
    return jsonify({'status': 'ok', 'message': 'Backend is running!'}), 200

@app.route('/api/log_error', methods=['POST'])
def log_error():
    try:
        data = request.get_json()
        error_msg = data.get('error', 'Unknown error')
        with open('frontend_error.log', 'w') as f:
            f.write(error_msg)
        print("FRONTEND ERROR RECEIVED AND LOGGED:", error_msg)
        return jsonify({'status': 'logged'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# Socket.IO event handlers
@socketio.on('connect')
def handle_connect():
    print(f"Client connected: {request.sid}")

@socketio.on('disconnect')
def handle_disconnect():
    print(f"Client disconnected: {request.sid}")

@socketio.on('subscribe_stocks')
def handle_subscribe_stocks(data):
    tokens = data.get('tokens')
    mode = data.get('mode', 2)

    print(f"Subscription request received: tokensCount={len(tokens) if tokens else 0}, mode={mode}")

    if not tokens or not isinstance(tokens, list):
        emit('subscription_error', {'message': 'Invalid stocks data'})
        return

    if not ws_manager.is_connected:
        try:
            print("Angel One WebSocket not connected, attempting to connect...")
            from routes.angel import get_session_credentials
            credentials = get_session_credentials()
            
            ws_manager.connect(credentials)
            
            # Wait for connection to establish
            retries = 10
            while not ws_manager.is_connected and retries > 0:
                time.sleep(0.5)
                retries -= 1
                
            if not ws_manager.is_connected:
                raise Exception("Timed out waiting for WebSocket to connect")
        except Exception as e:
            print(f"Failed to connect to Angel One: {e}")
            emit('subscription_error', {'message': f"Failed to connect to market data: {str(e)}"})
            return

    result = ws_manager.subscribe_to_stocks(tokens, mode)
    emit('subscription_result', result)

@socketio.on('unsubscribe_stocks')
def handle_unsubscribe_stocks(data):
    tokens = data.get('tokens')
    print(f"Unsubscribe request: tokensCount={len(tokens) if tokens else 0}")
    if tokens:
        result = ws_manager.unsubscribe_from_stocks(tokens)
        emit('unsubscription_result', result)

@socketio.on('get_subscriptions')
def handle_get_subscriptions():
    subscriptions = ws_manager.get_subscriptions()
    emit('subscriptions_status', subscriptions)

@socketio.on('get_status')
def handle_get_status():
    ws_status = ws_manager.get_status()
    sub_status = ws_manager.get_subscriptions()
    
    emit('status', {
        'webSocket': ws_status,
        'subscriptions': sub_status,
        'stream': {'tickCount': 0, 'lastTickTime': None, 'uptime': 0}
    })

# Start Scheduler
from cron.scheduler import start_scheduler
start_scheduler()

if __name__ == '__main__':
    port = int(os.getenv("PORT", 5000))
    # Run the server using socketio.run
    socketio.run(app, host='0.0.0.0', port=port, debug=False, allow_unsafe_werkzeug=True)
