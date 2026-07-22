import time
import queue
import threading
import requests
from SmartApi import SmartConnect
from utils.logger import create_logger
from config.exchanges_config import get_exchange_config

logger = create_logger('AngelOneREST')

class AngelOneRestAPI:
    def __init__(self):
        self.smart_api = None
        self.is_initialized = False
        self.credentials = None
        self._last_cred_check = 0
        
        self.candle_queue = queue.Queue()
        self.candle_worker_thread = None
        self.CANDLE_REQUEST_DELAY = 0.350  # 350 ms
        self.MAX_RETRIES = 3

    def _check_and_update_credentials(self, force=False):
        now = time.time()
        # Avoid querying DB repeatedly if REST API is initialized and last check was recent (< 5 mins)
        if not force and self.is_initialized and (now - self._last_cred_check < 300):
            return
            
        try:
            self._last_cred_check = now
            from models.angel_one_credential import AngelOneCredential
            credential_doc = AngelOneCredential.objects().first()
            if credential_doc and credential_doc.jwtToken:
                if not self.is_initialized or not self.credentials or self.credentials.get('jwtToken') != credential_doc.jwtToken:
                    logger.info("REST API token out of sync. Reloading from DB...")
                    self.initialize({
                        'jwtToken': credential_doc.jwtToken,
                        'apiKey': credential_doc.angel_api_key,
                        'clientCode': credential_doc.angel_client_id,
                        'feedToken': credential_doc.feedToken
                    })
        except Exception as e:
            logger.warn(f"Failed to check/sync credentials from DB: {e}")

    def initialize(self, credentials):
        try:
            jwt_token = credentials.get('jwtToken')
            api_key = credentials.get('apiKey')
            client_code = credentials.get('clientCode')

            if not jwt_token or not api_key or not client_code:
                raise ValueError('Missing required credentials')

            self.credentials = {
                'jwtToken': jwt_token,
                'apiKey': api_key,
                'clientCode': client_code
            }

            self.smart_api = SmartConnect(api_key=api_key)
            clean_token = jwt_token.replace('Bearer ', '') if jwt_token else jwt_token
            self.smart_api.setAccessToken(clean_token)
            
            self.is_initialized = True
            logger.success('REST API initialized/updated with fresh credentials')
            
            if not self.candle_worker_thread or not self.candle_worker_thread.is_alive():
                self.candle_worker_thread = threading.Thread(target=self._process_candle_queue, daemon=True)
                self.candle_worker_thread.start()
                
            return {'success': True}
        except Exception as error:
            logger.error('Failed to initialize REST API:', error)
            raise error

    def get_quotes(self, stocks):
        self._check_and_update_credentials()
        if not self.is_initialized:
            raise Exception('REST API not initialized')

        try:
            logger.info(f"Fetching quotes for {len(stocks)} stocks")
            exchange_groups = self._group_by_exchange(stocks)
            all_quotes = []

            for exch_seg, stock_list in exchange_groups.items():
                quotes = self._fetch_exchange_quotes(exch_seg, stock_list)
                all_quotes.extend(quotes)

            logger.success(f"Fetched {len(all_quotes)} quotes successfully")
            return all_quotes
        except Exception as error:
            logger.error('Failed to fetch quotes:', error)
            raise error

    def _fetch_exchange_quotes(self, exch_seg, stocks):
        exchange_config = get_exchange_config(exch_seg)
        if not exchange_config:
            logger.warn(f"Unsupported exchange: {exch_seg}")
            return []

        try:
            quotes = []
            api_url = 'https://apiconnect.angelbroking.com/rest/secure/angelbroking/market/v1/quote/'
            
            chunk_size = 50
            chunks = [stocks[i:i + chunk_size] for i in range(0, len(stocks), chunk_size)]
            
            logger.info(f"Fetching quotes for {exch_seg} in {len(chunks)} batches...")

            for i, chunk in enumerate(chunks):
                try:
                    token = self.credentials['jwtToken']
                    auth_header = token if token.startswith("Bearer ") else f"Bearer {token}"
                    headers = {
                        'Authorization': auth_header,
                        'Content-Type': 'application/json',
                        'Accept': 'application/json',
                        'X-UserType': 'USER',
                        'X-SourceID': 'WEB',
                        'X-ClientLocalIP': '127.0.0.1',
                        'X-ClientPublicIP': '127.0.0.1',
                        'X-MACAddress': 'MAC_ADDRESS',
                        'X-PrivateKey': self.credentials['apiKey']
                    }
                    
                    payload = {
                        'mode': 'FULL',
                        'exchangeTokens': {
                            exch_seg: [s['token'] for s in chunk]
                        }
                    }
                    
                    response = requests.post(api_url, headers=headers, json=payload, timeout=(3.0, 5.0))
                    
                    if response.status_code != 200:
                        logger.error(f"API HTTP Error {response.status_code} for {exch_seg} (Batch {i + 1}): {response.text}")
                        continue

                    result = response.json()
                    
                    if result.get('status') and result.get('data') and result['data'].get('fetched'):
                        for stock_data in result['data']['fetched']:
                            token = stock_data.get('symbolToken') or stock_data.get('token')
                            stock = next((s for s in chunk if s['token'] == token), None)
                            if stock:
                                quotes.append({
                                    'token': token,
                                    'exch_seg': exch_seg,
                                    'symbol': stock.get('symbol') or stock.get('name') or '',
                                    'ltp': stock_data.get('ltp'),
                                    'change': stock_data.get('netChange'),
                                    'percentChange': stock_data.get('percentChange'),
                                    'open': stock_data.get('open'),
                                    'high': stock_data.get('high'),
                                    'low': stock_data.get('low'),
                                    'close': stock_data.get('close'),
                                    'volume': stock_data.get('tradeVolume') or stock_data.get('volume') or 0,
                                    'oi': stock_data.get('opnInterest') or stock_data.get('openInterest') or 0,
                                    'oiChange': stock_data.get('netchangeInOI') or stock_data.get('netChangeinOpenInterest') or 0,
                                    'timestamp': int(time.time() * 1000)
                                })
                    else:
                        logger.error(f"API Error for {exch_seg} (Batch {i + 1}): {result}")
                except requests.exceptions.Timeout:
                    logger.error(f"Batch {i + 1} Timed out for {exch_seg}")
                except requests.exceptions.RequestException as req_err:
                    logger.error(f"Batch {i + 1} HTTP Request Error for {exch_seg}: {req_err}")
                except Exception as e:
                    logger.error(f"Batch {i + 1} Error for {exch_seg}: {e}")
            
            logger.info(f"Processed {len(quotes)} quotes for {exch_seg}")
            return quotes
        except Exception as error:
            logger.error(f"Exchange {exch_seg} quotes fetch failed: {error}")
            return []

    def get_single_quote(self, token, exch_seg='NSE'):
        quotes = self.get_quotes([{'token': token, 'exch_seg': exch_seg}])
        return quotes[0] if quotes else None

    def get_market_depth(self, token, exch_seg='NSE'):
        self._check_and_update_credentials()
        if not self.is_initialized:
            raise Exception('REST API not initialized')

        api_url = 'https://apiconnect.angelbroking.com/rest/secure/angelbroking/market/v1/quote/'

        try:
            token = self.credentials['jwtToken']
            auth_header = token if token.startswith("Bearer ") else f"Bearer {token}"
            headers = {
                'Authorization': auth_header,
                'Content-Type': 'application/json',
                'Accept': 'application/json',
                'X-UserType': 'USER',
                'X-SourceID': 'WEB',
                'X-ClientLocalIP': '127.0.0.1',
                'X-ClientPublicIP': '127.0.0.1',
                'X-MACAddress': 'MAC_ADDRESS',
                'X-PrivateKey': self.credentials['apiKey']
            }
            
            payload = {
                'mode': 'FULL',
                'exchangeTokens': {
                    exch_seg: [token]
                }
            }
            
            response = requests.post(api_url, headers=headers, json=payload, timeout=(3.0, 5.0))
            if response.status_code != 200:
                logger.error(f"API HTTP Error {response.status_code} for Market Depth: {response.text}")
                return None

            result = response.json()
            if result.get('status') and result.get('data') and result['data'].get('fetched'):
                return result['data']['fetched'][0]
            else:
                logger.warn(f"No depth data returned for token: {token}")
                return None
        except Exception as error:
            logger.error(f"Market Depth fetch failed for token {token}: {error}")
            return None

    def get_candle_data(self, params):
        self._check_and_update_credentials()
        if not self.is_initialized:
            raise Exception('REST API not initialized')

        exchange = params.get('exchange', 'NSE')
        symboltoken = params.get('symboltoken')
        interval = params.get('interval')
        fromdate = params.get('fromdate')
        todate = params.get('todate')

        if not symboltoken or not interval or not fromdate or not todate:
            logger.error('Missing required parameters for get_candle_data')
            return []

        result_container = {}
        event = threading.Event()

        self.candle_queue.put({
            'params': {
                'exchange': exchange,
                'symboltoken': symboltoken,
                'interval': interval,
                'fromdate': fromdate,
                'todate': todate
            },
            'result_container': result_container,
            'event': event,
            'retries': 0
        })

        event.wait()
        return result_container.get('data', [])

    def _process_candle_queue(self):
        while True:
            try:
                item = self.candle_queue.get()
                params = item['params']
                
                logger.info(f"Processing candle data: {params['symboltoken']}, {params['fromdate']} to {params['todate']}")

                attempt = 0
                success = False
                
                while attempt <= self.MAX_RETRIES and not success:
                    try:
                        response = self.smart_api.getCandleData(params)
                        
                        if response and response.get('status') and response.get('data'):
                            logger.success(f"Fetched {len(response['data'])} candles for {params['symboltoken']}")
                            item['result_container']['data'] = response['data']
                            success = True
                        else:
                            logger.warn(f"No candle data returned for {params['symboltoken']}. Response: {response}")
                            item['result_container']['data'] = []
                            success = True
                    except Exception as err:
                        error_msg = str(err)
                        is_rate_limit = (
                            'Too Many Requests' in error_msg or 
                            '429' in error_msg or
                            'exceeding access rate' in error_msg.lower() or
                            'access denied' in error_msg.lower()
                        )
                        
                        if is_rate_limit and attempt < self.MAX_RETRIES:
                            attempt += 1
                            logger.warn(f"Rate limit hit for {params['symboltoken']}. Retry {attempt}/{self.MAX_RETRIES}...")
                            time.sleep(self.CANDLE_REQUEST_DELAY * 4) # Sleep slightly longer on rate limit
                        else:
                            logger.error(f"Failed to fetch candles for {params['symboltoken']}: {err}")
                            item['result_container']['data'] = []
                            success = True

                item['event'].set()
                self.candle_queue.task_done()
                
                time.sleep(self.CANDLE_REQUEST_DELAY)
            except Exception as e:
                logger.error(f"Error in candle queue worker: {e}")

    def _group_by_exchange(self, stocks):
        groups = {}
        for stock in stocks:
            exch_seg = stock.get('exch_seg', 'NSE')
            if exch_seg not in groups:
                groups[exch_seg] = []
            groups[exch_seg].append(stock)
        return groups

rest_api = AngelOneRestAPI()
