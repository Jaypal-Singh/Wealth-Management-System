import time
import threading
from SmartApi.smartWebSocketV2 import SmartWebSocketV2
from utils.logger import create_logger
from config.exchanges_config import get_exchange_type_id
from constants.subscription_modes import SUBSCRIPTION_MODES
from utils.validators import normalize_stock_tokens

logger = create_logger('WebSocketManager')

class WebSocketManager:
    def __init__(self):
        self.ws = None
        self.is_connected = False
        self.credentials = None
        self.subscriptions = {}  # key: "token_exchSeg", value: {token, exch_seg, mode, symbol, instrumenttype}
        self.socketio = None

    def set_socketio(self, socketio):
        self.socketio = socketio

    def connect(self, credentials):
        try:
            feed_token = credentials.get('feedToken')
            jwt_token = credentials.get('jwtToken')
            client_code = credentials.get('clientCode')
            api_key = credentials.get('apiKey')

            if not feed_token or not jwt_token or not client_code:
                raise ValueError('Missing required credentials (feedToken, jwtToken, clientCode)')

            self.credentials = credentials

            # Instantiate SmartWebSocketV2
            self.ws = SmartWebSocketV2(jwt_token, api_key, client_code, feed_token)

            # Assign callbacks
            self.ws.on_open = self._on_open
            self.ws.on_data = self._on_data
            self.ws.on_error = self._on_error
            self.ws.on_close = self._on_close

            # Run connect in background thread so it doesn't block the Flask server
            threading.Thread(target=self.ws.connect, daemon=True).start()

            logger.info('WebSocket connection thread started')
            return {'success': True}
        except Exception as error:
            logger.error('Angel One WebSocket connection failed:', error)
            self.is_connected = False
            raise error

    def _on_open(self, ws):
        self.is_connected = True
        logger.success('Connected to Angel One WebSocket')
        
        # Re-subscribe if we have existing active subscriptions
        if self.subscriptions:
            logger.info(f"Re-subscribing to {len(self.subscriptions)} active tokens...")
            grouped = {}
            for sub in self.subscriptions.values():
                exch = sub['exch_seg']
                mode = sub['mode']
                token = sub['token']
                
                key = (exch, mode)
                if key not in grouped:
                    grouped[key] = []
                grouped[key].append(token)
                
            for (exch, mode), tokens in grouped.items():
                exch_type_id = get_exchange_type_id(exch)
                if exch_type_id:
                    correlation_id = f"re_sub_{exch.lower()}_{int(time.time())}"
                    token_list = [{'exchangeType': exch_type_id, 'tokens': tokens}]
                    self.ws.subscribe(correlation_id, mode, token_list)

    def _on_data(self, ws, data):
        if data == 'pong' or data == 'ping':
            return

        if not hasattr(self, '_tick_count'):
            self._tick_count = 0
        self._tick_count += 1
        if self._tick_count % 100 == 0:
            logger.info(f"Streamed {self._tick_count} ticks to clients...")

        if self.socketio:
            self.socketio.emit('tick_data', data)

            # Process tick for paper auto-trader live tracking
            try:
                from signals.auto_trader import process_live_price_tick
                if isinstance(data, dict):
                    token = data.get('token')
                    sub = None
                    if token:
                        for exch in ['NSE', 'BSE', 'NFO', 'BFO']:
                            sub = self.subscriptions.get(f"{token}_{exch}")
                            if sub:
                                break
                    
                    symbol = sub.get('symbol') if sub else None
                    if not symbol:
                        symbol = data.get('symbol') or data.get('tradingsymbol')
                    
                    if symbol:
                        # Popular index mapping to map 'Nifty 50' or 'Nifty Bank' to 'NIFTY' or 'BANKNIFTY'
                        index_map = {
                            'Nifty 50': 'NIFTY',
                            'NIFTY': 'NIFTY',
                            'BANKNIFTY': 'BANKNIFTY',
                            'Nifty Bank': 'BANKNIFTY',
                            'FINNIFTY': 'FINNIFTY',
                            'Nifty Fin Service': 'FINNIFTY',
                            'MIDCPNIFTY': 'MIDCPNIFTY',
                            'SENSEX': 'SENSEX',
                            'BSE SENSEX': 'SENSEX'
                        }
                        
                        mapped_symbol = index_map.get(symbol)
                        if not mapped_symbol and symbol in index_map.values():
                            mapped_symbol = symbol
                            
                        # If a subscription exists, check if it's actually a spot index (not option/derivative)
                        is_spot_index = True
                        if sub:
                            instrumenttype = sub.get('instrumenttype')
                            # Options have instrumenttype OPTIDX or OPTSTK, futures have FUTIDX or FUTSTK
                            if instrumenttype not in ['', 'AMXIDX', None]:
                                is_spot_index = False
                        
                        if mapped_symbol and is_spot_index:
                            ltp = (float(data.get('last_traded_price') or data.get('ltp') or 0)) / (100 if 'last_traded_price' in data else 1)
                            if ltp > 0:
                                process_live_price_tick(mapped_symbol, ltp, socketio=self.socketio)
            except Exception as tick_err:
                logger.warn(f"Error processing tick for auto trader: {tick_err}")

    def _on_error(self, ws, error):
        logger.error('WebSocket Error:', error)
        if self.socketio:
            self.socketio.emit('websocket_error', {
                'message': str(error),
                'timestamp': int(time.time() * 1000)
            })

    def _on_close(self, ws, code, reason):
        logger.warn(f"Angel One WebSocket closed: {code} - {reason}")
        self.is_connected = False
        if self.socketio:
            self.socketio.emit('websocket_disconnected', {
                'timestamp': int(time.time() * 1000)
            })

    def subscribe_to_stocks(self, stocks, mode=SUBSCRIPTION_MODES['QUOTE']):
        logger.info(f"subscribe_to_stocks called for {len(stocks)} stocks, mode={mode}")
        normalized_stocks = normalize_stock_tokens(stocks)

        if not normalized_stocks:
            logger.warn('No valid stocks to subscribe')
            return {'success': False, 'message': 'No valid stocks provided'}

        # 1. Update self.subscriptions first with the new tokens
        for stock in normalized_stocks:
            exch = stock['exch_seg']
            key = f"{stock['token']}_{exch}"
            self.subscriptions[key] = {
                'token': stock['token'],
                'exch_seg': exch,
                'mode': mode,
                'symbol': stock['symbol'],
                'instrumenttype': stock['instrumenttype']
            }

        # 2. Group ALL current active subscriptions by exchange and mode
        grouped = {}
        for sub in self.subscriptions.values():
            exch = sub['exch_seg']
            sub_mode = sub['mode']
            
            group_key = (exch, sub_mode)
            if group_key not in grouped:
                grouped[group_key] = []
            if sub['token'] not in grouped[group_key]:
                grouped[group_key].append(sub['token'])

        # 3. Call self.ws.subscribe for each group
        total_subscribed = 0
        breakdown = {}

        for (exch, sub_mode), tokens in grouped.items():
            exch_type_id = get_exchange_type_id(exch)
            if not exch_type_id:
                logger.error(f"Unsupported exchange segment: {exch}")
                continue

            correlation_id = f"sub_{exch.lower()}_{int(time.time() * 1000)}"

            if self.ws and self.is_connected:
                token_list = [{'exchangeType': exch_type_id, 'tokens': tokens}]
                logger.info(f"Sending WebSocket subscribe for {exch} (mode {sub_mode}): {tokens}")
                try:
                    self.ws.subscribe(correlation_id, sub_mode, token_list)
                    total_subscribed += len(tokens)
                    breakdown[exch] = breakdown.get(exch, 0) + len(tokens)
                except Exception as sub_err:
                    logger.error(f"WebSocket subscription failed on active socket: {sub_err}")
                    self.is_connected = False
            else:
                logger.error("Cannot subscribe - WebSocket not connected")

        return {
            'success': total_subscribed > 0 or len(self.subscriptions) > 0,
            'totalSubscribed': total_subscribed,
            'exchangeBreakdown': breakdown,
            'totalSubscriptions': len(self.subscriptions)
        }

    def unsubscribe_from_stocks(self, tokens):
        logger.info(f"Unsubscribing from {len(tokens)} tokens")
        grouped = {}
        
        for token in tokens:
            token_str = token['token'] if isinstance(token, dict) else str(token)
            
            keys_to_remove = []
            for key, sub in list(self.subscriptions.items()):
                if sub['token'] == token_str:
                    exch = sub['exch_seg']
                    if exch not in grouped:
                        grouped[exch] = []
                    grouped[exch].append(token_str)
                    keys_to_remove.append(key)
            
            for k in keys_to_remove:
                del self.subscriptions[k]

        for exch, token_list in grouped.items():
            exch_type_id = get_exchange_type_id(exch)
            if exch_type_id and self.ws and self.is_connected:
                correlation_id = f"unsub_{exch.lower()}_{int(time.time())}"
                token_list_payload = [{'exchangeType': exch_type_id, 'tokens': token_list}]
                self.ws.unsubscribe(correlation_id, SUBSCRIPTION_MODES['QUOTE'], token_list_payload)
                logger.info(f"Unsubscribed from {len(token_list)} tokens in {exch}")

        return {'success': True}

    def get_subscriptions(self):
        return {
            'total': len(self.subscriptions),
            'subscriptions': list(self.subscriptions.values())
        }

    def get_status(self):
        return {
            'isConnected': self.is_connected,
            'hasCredentials': self.credentials is not None
        }

    def disconnect(self):
        if self.ws:
            try:
                self.ws.close()
                self.is_connected = False
                logger.info('WebSocket disconnected')
            except Exception as e:
                logger.error('Error disconnecting WebSocket:', e)

ws_manager = WebSocketManager()
