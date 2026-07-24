from flask import Blueprint, request, jsonify
import os
import json
import time
import requests
import datetime
from models.option_chain_cache import OptionChainCache
from models.instrument import Instrument
from middleware.auth_middleware import protect
from routes.angel import get_session_credentials, perform_angel_login
from utils.logger import create_logger

logger = create_logger('OptionChain')
option_chain_bp = Blueprint('option_chain', __name__)

# In-memory cache
greeks_cache = {}
CACHE_TTL_MS = 60 * 1000  # 60 seconds

# ── In-memory ScripMaster cache (avoid re-reading 39 MB JSON from disk) ──
_scrip_master_cache = None
_scrip_master_load_time = 0
SCRIP_CACHE_TTL = 3600  # seconds – refresh every hour

def _get_scrip_master():
    """Return the in-memory list of all instruments from ScripMaster.json.
    Loads from disk at most once per SCRIP_CACHE_TTL seconds."""
    global _scrip_master_cache, _scrip_master_load_time
    now = time.time()
    if _scrip_master_cache is not None and (now - _scrip_master_load_time) < SCRIP_CACHE_TTL:
        return _scrip_master_cache
    try:
        scrip_path = os.path.abspath('ScripMaster.json')
        if os.path.exists(scrip_path):
            with open(scrip_path, 'r', encoding='utf-8') as f:
                _scrip_master_cache = json.load(f)
            _scrip_master_load_time = now
            logger.info(f"Loaded ScripMaster.json into memory cache ({len(_scrip_master_cache)} instruments)")
            return _scrip_master_cache
    except Exception as e:
        logger.warn(f"Failed to load ScripMaster.json: {e}")
    return []

def get_cache_key(name, expirydate):
    return f"{name}:{expirydate}"

def get_cached(name, expirydate):
    key = get_cache_key(name, expirydate)
    entry = greeks_cache.get(key)
    if entry and (int(time.time() * 1000) - entry['timestamp'] < CACHE_TTL_MS):
        logger.info(f"Memory cache HIT for {key}")
        return entry['data']
    if entry:
        greeks_cache.pop(key, None)
    return None

def set_cache(name, expirydate, data):
    key = get_cache_key(name, expirydate)
    greeks_cache[key] = {'data': data, 'timestamp': int(time.time() * 1000)}
    if len(greeks_cache) > 50:
        oldest = list(greeks_cache.keys())[0]
        greeks_cache.pop(oldest, None)

def save_to_db(name, expirydate, option_chain):
    try:
        OptionChainCache.objects(name=name, expirydate=expirydate).update_one(
            set__data=option_chain,
            set__count=len(option_chain),
            set__updatedAt=datetime.datetime.utcnow(),
            upsert=True
        )
        logger.info(f"DB cache saved for {name}:{expirydate}")
    except Exception as err:
        logger.warn(f"DB cache save failed: {err}")

def get_from_db(name, expirydate):
    try:
        cached = OptionChainCache.objects(name=name, expirydate=expirydate).first()
        if cached and cached.data:
            logger.info(f"DB cache HIT for {name}:{expirydate} ({len(cached.data)} strikes)")
            return cached
    except Exception as err:
        logger.warn(f"DB cache read failed: {err}")
    return None

def fetch_with_retry(url, options, max_retries=3):
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            response = requests.post(url, headers=options['headers'], json=options['json'], timeout=10)
            raw_text = response.text

            if response.status_code == 403 and attempt < max_retries:
                delay_ms = (2 ** attempt)
                logger.warn(f"Rate limited (403). Retry {attempt}/{max_retries} after {delay_ms}s...")
                time.sleep(delay_ms)
                continue

            return response, raw_text
        except Exception as err:
            last_error = err
            if attempt < max_retries:
                delay_ms = (2 ** attempt)
                logger.warn(f"Fetch error: {err}. Retry {attempt}/{max_retries} after {delay_ms}s...")
                time.sleep(delay_ms)
                
    raise last_error or Exception('All retry attempts failed')

@option_chain_bp.route('/greeks', methods=['POST'])
@protect
def get_option_greeks():
    try:
        body = request.get_json() or {}
        name = body.get('name')
        expirydate = body.get('expirydate')

        if not name or not expirydate:
            return jsonify({'success': False, 'message': 'name and expirydate are required'}), 400

        SUPPORTED_INDICES = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'MIDCPNIFTY', 'SENSEX']
        if name not in SUPPORTED_INDICES:
            logger.warn(f"Rejected unsupported index name: \"{name}\"")
            return jsonify({
                'success': False,
                'message': f"Option Greeks are only available for indices: {', '.join(SUPPORTED_INDICES)}. \"{name}\" is not supported."
            }), 400

        # Check memory cache
        mem_cached = get_cached(name, expirydate)
        if mem_cached:
            return jsonify({'success': True, **mem_cached, 'fromCache': True})

        # Fetch fresh credentials
        try:
            credentials = get_session_credentials()
        except Exception as login_err:
            print('Login failed:', login_err)
            db_cached = get_from_db(name, expirydate)
            if db_cached:
                return jsonify({
                    'success': True,
                    'data': db_cached.data,
                    'name': name,
                    'expiry': expirydate,
                    'count': db_cached.count,
                    'fromCache': True,
                    'cachedAt': db_cached.updatedAt.isoformat()
                })
            return jsonify({'success': False, 'message': 'Login failed: ' + str(login_err)}), 401

        if not credentials or not credentials.get('jwtToken'):
            return jsonify({'success': False, 'message': 'Not authenticated. Please login first.'}), 401

        logger.info(f"Option Greeks Request: {name} / {expirydate}")
        api_url = 'https://apiconnect.angelbroking.com/rest/secure/angelbroking/marketData/v1/optionGreek'

        jwt_token = credentials['jwtToken']
        auth_header = jwt_token if jwt_token.startswith("Bearer ") else f"Bearer {jwt_token}"

        headers = {
            'Authorization': auth_header,
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'X-UserType': 'USER',
            'X-SourceID': 'WEB',
            'X-ClientLocalIP': '127.0.0.1',
            'X-ClientPublicIP': '127.0.0.1',
            'X-MACAddress': 'MAC_ADDRESS',
            'X-PrivateKey': credentials['apiKey']
        }

        payload = {'name': name, 'expirydate': expirydate}
        
        result = None
        last_error = None

        try:
            response, raw_text = fetch_with_retry(api_url, {'headers': headers, 'json': payload})
            
            print(f"🔍 [OptionGreeks] Raw Response length: {len(raw_text)}")
            logger.info(f"HTTP {response.status_code}")

            if response.status_code == 200:
                result = response.json()
                
                # Check for "Invalid Token" response from Angel One
                if result and not result.get('status') and result.get('message') == 'Invalid Token':
                    logger.info("Invalid token response from Angel One. Performing force re-login and retry...")
                    credentials = perform_angel_login()
                    jwt_token = credentials['jwtToken']
                    auth_header = jwt_token if jwt_token.startswith("Bearer ") else f"Bearer {jwt_token}"
                    headers['Authorization'] = auth_header
                    headers['X-PrivateKey'] = credentials['apiKey']
                    
                    response, raw_text = fetch_with_retry(api_url, {'headers': headers, 'json': payload})
                    print(f"🔍 [OptionGreeks Retry] Raw Response length: {len(raw_text)}")
                    if response.status_code == 200:
                        result = response.json()
            else:
                if response.status_code == 403:
                    last_error = 'API rate limit exceeded (403). Please wait and try again.'
                else:
                    last_error = f"HTTP {response.status_code}: {raw_text[:200]}"
                try:
                    result = response.json()
                except Exception:
                    pass
        except Exception as fetch_err:
            print('Fetch error:', fetch_err)
            last_error = str(fetch_err)

        if result and result.get('status') and result.get('data'):
            strike_map = {}
            
            # Lookup tokens from Instrument collection (DB) first, fallback to JSON
            scrip_tokens = list(Instrument.objects(
                name=name,
                expiry=expirydate,
                exch_seg__in=['NFO', 'BFO'],
                instrumenttype='OPTIDX'
            ).only('token', 'symbol', 'lotsize', 'exch_seg', 'strike'))

            if not scrip_tokens:
                # Fallback to cached ScripMaster.json
                all_scrips = _get_scrip_master()
                scrip_tokens = [
                    s for s in all_scrips
                    if s.get('name') == name 
                    and s.get('expiry') == expirydate
                    and s.get('exch_seg') in ['NFO', 'BFO']
                    and s.get('instrumenttype') == 'OPTIDX'
                ]

            for item in result['data']:
                try:
                    strike = float(item.get('strikePrice', 0))
                except ValueError:
                    continue

                if strike not in strike_map:
                    strike_map[strike] = {'strikePrice': strike, 'CE': None, 'PE': None}

                strike_str = f"{(strike * 100):.6f}"
                
                # Find scrip info matching strike & optionType
                scrip_info = None
                for s in scrip_tokens:
                    # s can be a dict (from JSON) or an Instrument object
                    s_strike = s.get('strike') if isinstance(s, dict) else s.strike
                    s_symbol = s.get('symbol') if isinstance(s, dict) else s.symbol
                    
                    if s_strike == strike_str and s_symbol.endswith(item.get('optionType', '')):
                        scrip_info = s
                        break

                greek_data = {
                    'delta': float(item.get('delta') or 0.0),
                    'gamma': float(item.get('gamma') or 0.0),
                    'theta': float(item.get('theta') or 0.0),
                    'vega': float(item.get('vega') or 0.0),
                    'impliedVolatility': float(item.get('impliedVolatility') or 0.0),
                    'tradeVolume': float(item.get('tradeVolume') or 0.0),
                    'token': scrip_info.get('token') if isinstance(scrip_info, dict) else (scrip_info.token if scrip_info else None),
                    'symbol': scrip_info.get('symbol') if isinstance(scrip_info, dict) else (scrip_info.symbol if scrip_info else None),
                    'lotsize': int(scrip_info.get('lotsize')) if isinstance(scrip_info, dict) and scrip_info.get('lotsize') else (int(scrip_info.lotsize) if scrip_info and scrip_info.lotsize else None),
                    'exch_seg': scrip_info.get('exch_seg') if isinstance(scrip_info, dict) else (scrip_info.exch_seg if scrip_info else ( 'BFO' if name == 'SENSEX' else 'NFO' ))
                }

                if item.get('optionType') == 'CE':
                    strike_map[strike]['CE'] = greek_data
                elif item.get('optionType') == 'PE':
                    strike_map[strike]['PE'] = greek_data

            option_chain = list(strike_map.values())
            option_chain.sort(key=lambda x: x['strikePrice'])

            logger.success(f"Option Greeks: {len(option_chain)} strikes for {name}")

            response_data = {
                'data': option_chain,
                'name': name,
                'expiry': expirydate,
                'count': len(option_chain)
            }

            set_cache(name, expirydate, response_data)
            save_to_db(name, expirydate, option_chain)

            return jsonify({'success': True, **response_data})

        # Try fallback from DB cache if API returned no data
        db_cached = get_from_db(name, expirydate)
        if db_cached:
            logger.info(f"Serving DB cached data for {name}:{expirydate}")
            return jsonify({
                'success': True,
                'data': db_cached.data,
                'name': name,
                'expiry': expirydate,
                'count': db_cached.count,
                'fromCache': True,
                'cachedAt': db_cached.updatedAt.isoformat()
            })

        return jsonify({
            'success': False,
            'message': last_error or 'No Data Available',
            'debug': {
                'sentName': name,
                'sentExpiry': expirydate,
                'apiStatus': result.get('status') if result else None,
                'apiMessage': result.get('message') if result else None,
                'apiErrorCode': result.get('errorcode') if result else None
            }
        })
    except Exception as e:
        print('💀 Option Greeks Controller Error:', e)
        return jsonify({'success': False, 'message': 'Internal server error: ' + str(e)}), 500

@option_chain_bp.route('/expiries', methods=['GET'])
def get_expiries():
    try:
        expiries_path = os.path.abspath('expiries.json')
        if not os.path.exists(expiries_path):
            return jsonify({'success': False, 'message': 'Expiries not found'}), 404
            
        with open(expiries_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            
        return jsonify({
            'success': True,
            'data': data
        })
    except Exception as error:
        logger.warn(f"Error reading expiries: {error}")
        return jsonify({'success': False, 'message': 'Failed to load expiries'}), 500

@option_chain_bp.route('/custom/expiries/<name>', methods=['GET'])
def get_custom_expiries(name):
    try:
        if not name:
            return jsonify({'success': False, 'message': 'Stock/Index name is required'}), 400

        # Find distinct expiries from DB
        expiries = list(Instrument.objects(
            name=name, 
            instrumenttype__in=['OPTIDX', 'OPTSTK']
        ).distinct('expiry'))

        if not expiries:
            # Fallback to cached ScripMaster.json
            all_scrips = _get_scrip_master()
            expiries = list(set([
                s.get('expiry') for s in all_scrips
                if s.get('name') == name and s.get('instrumenttype') in ['OPTIDX', 'OPTSTK'] and s.get('expiry')
            ]))

        if not expiries:
            return jsonify({'success': False, 'message': f"No expiries found for {name}"}), 404

        today = datetime.datetime.now()
        today = today.replace(hour=0, minute=0, second=0, microsecond=0)

        valid_expiries = []
        for exp_str in expiries:
            if not exp_str or len(exp_str) < 9:
                valid_expiries.append(exp_str)
                continue
            try:
                # E.g., 25JAN2024
                expiry_date = datetime.datetime.strptime(exp_str, '%d%b%Y')
                if expiry_date >= today:
                    valid_expiries.append(exp_str)
            except Exception:
                valid_expiries.append(exp_str)

        # Sort by converted dates
        def parse_date(date_str):
            try:
                return datetime.datetime.strptime(date_str, '%d%b%Y')
            except Exception:
                return datetime.datetime.fromtimestamp(0)

        sorted_expiries = sorted(valid_expiries, key=parse_date)

        return jsonify({
            'success': True,
            'data': sorted_expiries
        })
    except Exception as error:
        print(f"Error fetching custom expiries for {name}: {error}")
        return jsonify({'success': False, 'message': 'Failed to fetch Custom Expiries'}), 500

def get_greeks_lookup(name, expirydate):
    lookup = {}
    try:
        cached = get_cached(name, expirydate)
        data_items = cached.get('data') if (cached and isinstance(cached, dict)) else None
        if not data_items:
            db_cached = get_from_db(name, expirydate)
            if db_cached and db_cached.data:
                data_items = db_cached.data
        if data_items:
            for row in data_items:
                sp = float(row.get('strikePrice', 0))
                for opt_type in ['CE', 'PE']:
                    opt = row.get(opt_type)
                    if opt and isinstance(opt, dict):
                        lookup[(sp, opt_type)] = {
                            'delta': opt.get('delta'),
                            'gamma': opt.get('gamma'),
                            'theta': opt.get('theta'),
                            'vega': opt.get('vega'),
                            'impliedVolatility': opt.get('impliedVolatility')
                        }
    except Exception as e:
        logger.warn(f"Failed to build greeks lookup: {e}")
    return lookup

@option_chain_bp.route('/custom/chain', methods=['POST'])
@protect
def get_custom_option_chain():
    try:
        body = request.get_json() or {}
        name = body.get('name')
        expirydate = body.get('expirydate')

        if not name or not expirydate:
            return jsonify({'success': False, 'message': 'name and expirydate are required'}), 400

        options_docs = list(Instrument.objects(
            name=name,
            expiry=expirydate,
            instrumenttype__in=['OPTIDX', 'OPTSTK']
        ))

        if not options_docs:
            # Fallback to cached ScripMaster.json
            all_scrips = _get_scrip_master()
            options_docs = [
                s for s in all_scrips
                if s.get('name') == name 
                and s.get('expiry') == expirydate
                and s.get('instrumenttype') in ['OPTIDX', 'OPTSTK']
            ]

        if not options_docs:
            return jsonify({
                'success': False,
                'message': f"No option chain available for {name} expiring on {expirydate}"
            }), 404

        underlying_token = None
        underlying_exch_seg = None
        try:
            underlying = Instrument.objects(
                name=name,
                instrumenttype__in=['', 'AMXIDX', 'EQ'],
                exch_seg__in=['NSE', 'BSE']
            ).first()
            if underlying:
                underlying_token = underlying.token
                underlying_exch_seg = underlying.exch_seg
        except Exception as e:
            logger.warn(f"Failed to find underlying token for {name}: {e}")

        greeks_lookup = get_greeks_lookup(name, expirydate)
        strike_map = {}

        for item in options_docs:
            try:
                s_strike = item.get('strike') if isinstance(item, dict) else item.strike
                strike_price = float(s_strike) / 100.0
            except (ValueError, TypeError, AttributeError):
                continue

            if strike_price not in strike_map:
                strike_map[strike_price] = {'strikePrice': strike_price, 'CE': None, 'PE': None}

            s_token = item.get('token') if isinstance(item, dict) else item.token
            s_symbol = item.get('symbol') if isinstance(item, dict) else item.symbol
            s_lotsize = item.get('lotsize') if isinstance(item, dict) else item.lotsize
            s_exch_seg = item.get('exch_seg') if isinstance(item, dict) else item.exch_seg

            opt_type = 'CE' if (s_symbol and s_symbol.endswith('CE')) else 'PE'
            g_info = greeks_lookup.get((strike_price, opt_type), {})

            option_data = {
                'delta': g_info.get('delta'),
                'gamma': g_info.get('gamma'),
                'theta': g_info.get('theta'),
                'vega': g_info.get('vega'),
                'impliedVolatility': g_info.get('impliedVolatility'),
                'tradeVolume': None,
                'token': s_token,
                'symbol': s_symbol,
                'lotsize': int(s_lotsize) if s_lotsize else None,
                'exch_seg': s_exch_seg
            }

            if s_symbol and s_symbol.endswith('CE'):
                strike_map[strike_price]['CE'] = option_data
            elif s_symbol and s_symbol.endswith('PE'):
                strike_map[strike_price]['PE'] = option_data

        option_chain = [
            strike for strike in strike_map.values() 
            if (strike['CE'] and strike['CE']['token']) or (strike['PE'] and strike['PE']['token'])
        ]
        option_chain.sort(key=lambda x: x['strikePrice'])

        logger.success(f"Custom Option Chain generated: {len(option_chain)} strikes for {name}")

        return jsonify({
            'success': True,
            'data': option_chain,
            'name': name,
            'expiry': expirydate,
            'count': len(option_chain),
            'isCustom': True,
            'underlyingToken': underlying_token,
            'underlyingExchSeg': underlying_exch_seg
        })
    except Exception as error:
        print('💀 Custom Option Chain Error:', error)
        return jsonify({'success': False, 'message': 'Internal server error: ' + str(error)}), 500
