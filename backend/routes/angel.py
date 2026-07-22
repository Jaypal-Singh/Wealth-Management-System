from flask import Blueprint, request, jsonify
import datetime
import os
import pyotp
from mongoengine import Q
from config.angel_config import smart_api
from models.angel_one_credential import AngelOneCredential
from models.instrument import Instrument
from utils.market_hours import get_market_status as get_hours_status
from services.angel_one_rest_api import rest_api

angel_bp = Blueprint('angel', __name__)

_session_cache = {
    'data': None,
    'expiry': 0
}

def perform_angel_login():
    credential_doc = AngelOneCredential.objects().first()
    
    client_id = os.getenv("ANGEL_CLIENT_ID")
    password = os.getenv("ANGEL_PASSWORD")
    totp_key = os.getenv("ANGEL_TOTP_KEY")
    api_key = os.getenv("ANGEL_API_KEY")
    
    if credential_doc:
        updated = False
        if client_id and credential_doc.angel_client_id != client_id:
            credential_doc.angel_client_id = client_id
            updated = True
        if password and credential_doc.angel_password != password:
            credential_doc.angel_password = password
            updated = True
        if totp_key and credential_doc.angel_totp_key != totp_key:
            credential_doc.angel_totp_key = totp_key
            updated = True
        if api_key and credential_doc.angel_api_key != api_key:
            credential_doc.angel_api_key = api_key
            updated = True
            
        if updated:
            print("Syncing database AngelOneCredential with new .env values...")
            credential_doc.save()
    else:
        if not client_id or not password or not totp_key or not api_key:
            raise Exception('Angel One credentials not found in DB or ENV')
            
        credential_doc = AngelOneCredential(
            angel_client_id=client_id,
            angel_password=password,
            angel_totp_key=totp_key,
            angel_api_key=api_key
        )
        credential_doc.save()
        
    client_code = credential_doc.angel_client_id
    password = credential_doc.angel_password
    totp_key = credential_doc.angel_totp_key
    
    # Generate TOTP
    totp = pyotp.TOTP(totp_key)
    totp_token = totp.now()
    print(f"TOTP Generated: {totp_token}")
    
    data = smart_api.generateSession(client_code, password, totp_token)
    
    if data and data.get('status'):
        session_data = data.get('data', {})
        credential_doc.feedToken = session_data.get('feedToken')
        credential_doc.jwtToken = session_data.get('jwtToken')
        credential_doc.refreshToken = session_data.get('refreshToken')
        credential_doc.token_expiry = datetime.datetime.utcnow() + datetime.timedelta(hours=24)
        credential_doc.save()
        
        print("Login successful! Tokens saved to DB")
        
        res = {
            'status': True,
            'feedToken': session_data.get('feedToken'),
            'jwtToken': session_data.get('jwtToken'),
            'refreshToken': session_data.get('refreshToken'),
            'clientCode': client_code,
            'apiKey': credential_doc.angel_api_key
        }
        
        # Cache credentials in memory for 5 minutes
        _session_cache['data'] = res
        _session_cache['expiry'] = datetime.datetime.utcnow().timestamp() + 300
        
        # Initialize rest_api singleton immediately
        try:
            rest_api.initialize({
                'jwtToken': session_data.get('jwtToken'),
                'apiKey': credential_doc.angel_api_key,
                'clientCode': client_code,
                'feedToken': session_data.get('feedToken')
            })
        except Exception as api_err:
            print("Failed to initialize rest_api inside perform_angel_login:", api_err)
            
        return res
    else:
        raise Exception(data.get('message') if data else 'Login failed')

def get_session_credentials(force_refresh=False):
    now_ts = datetime.datetime.utcnow().timestamp()
    if not force_refresh and _session_cache['data'] and _session_cache['expiry'] > now_ts:
        return _session_cache['data']

    try:
        credential_doc = AngelOneCredential.objects().first()
        
        if not credential_doc or not credential_doc.feedToken:
            return perform_angel_login()
            
        now = datetime.datetime.utcnow()
        expiry = credential_doc.token_expiry or datetime.datetime.fromtimestamp(0)
        
        if expiry < now:
            return perform_angel_login()
            
        res = {
            'status': True,
            'feedToken': credential_doc.feedToken,
            'jwtToken': credential_doc.jwtToken,
            'refreshToken': credential_doc.refreshToken,
            'clientCode': credential_doc.angel_client_id,
            'apiKey': credential_doc.angel_api_key
        }
        _session_cache['data'] = res
        _session_cache['expiry'] = now_ts + 300
        return res
    except Exception as error:
        print(f"Get Session Credentials Error: {error}")
        raise error

@angel_bp.route('/login', methods=['POST'])
def login_angel_one():
    try:
        result = perform_angel_login()
        return jsonify({
            'status': True,
            'message': 'Login Successful',
            'feedToken': result['feedToken'],
            'jwtToken': result['jwtToken'],
            'refreshToken': result['refreshToken'],
            'clientCode': result['clientCode']
        })
    except Exception as error:
        print("Angel Login Error:", error)
        return jsonify({
            'status': False,
            'message': str(error) or 'Login failed'
        }), 500

@angel_bp.route('/tokens', methods=['GET'])
def get_stored_tokens():
    try:
        credential_doc = AngelOneCredential.objects().first()
        
        if not credential_doc or not credential_doc.feedToken:
            return jsonify({
                'status': False,
                'message': 'No tokens found in DB. Please login first.'
            }), 404

        now = datetime.datetime.utcnow()
        expiry = credential_doc.token_expiry or datetime.datetime.fromtimestamp(0)
        
        if expiry < now:
            return jsonify({
                'status': False,
                'message': 'Tokens expired. Please refresh.',
                'expired': True
            }), 401

        return jsonify({
            'status': True,
            'feedToken': credential_doc.feedToken,
            'jwtToken': credential_doc.jwtToken,
            'refreshToken': credential_doc.refreshToken,
            'clientCode': credential_doc.angel_client_id,
            'apiKey': credential_doc.angel_api_key,
            'expiresAt': credential_doc.token_expiry.isoformat()
        })
    except Exception as error:
        print('Get Tokens Error:', error)
        return jsonify({
            'status': False,
            'message': 'Error fetching tokens',
            'error': str(error)
        }), 500

@angel_bp.route('/market-status', methods=['GET'])
def get_market_status():
    try:
        status = get_hours_status()
        return jsonify({
            'success': True,
            'data': status
        })
    except Exception as error:
        print('Error fetching market status:', error)
        return jsonify({
            'success': False,
            'message': 'Failed to fetch market status',
            'error': str(error)
        }), 500

@angel_bp.route('/quotes', methods=['POST'])
def get_stock_quotes():
    try:
        data = request.get_json() or {}
        tokens = data.get('tokens')

        if not tokens or not isinstance(tokens, list) or len(tokens) == 0:
            return jsonify({
                'success': False,
                'message': 'Invalid tokens array'
            }), 400

        if not rest_api.is_initialized:
            credentials = get_session_credentials()
            rest_api.initialize(credentials)

        quotes = rest_api.get_quotes(tokens)

        return jsonify({
            'success': True,
            'data': quotes,
            'count': len(quotes)
        })
    except Exception as error:
        print('Error fetching quotes:', error)
        return jsonify({
            'success': False,
            'message': 'Failed to fetch quotes',
            'error': str(error)
        }), 500

@angel_bp.route('/market-depth', methods=['POST'])
def get_market_depth_route():
    try:
        data = request.get_json() or {}
        token = data.get('token')
        exch_seg = data.get('exch_seg') or 'NSE'

        if not token:
            return jsonify({
                'success': False,
                'message': 'Token is required'
            }), 400

        if not rest_api.is_initialized:
            credentials = get_session_credentials()
            rest_api.initialize(credentials)

        depth_data = rest_api.get_market_depth(token, exch_seg)

        if not depth_data:
            return jsonify({
                'success': False,
                'message': 'Market depth data not found for this token'
            }), 404

        return jsonify({
            'success': True,
            'data': depth_data
        })
    except Exception as error:
        print('Error fetching market depth:', error)
        return jsonify({
            'success': False,
            'message': 'Failed to fetch market depth',
            'error': str(error)
        }), 500

@angel_bp.route('/search', methods=['GET'])
def search_instruments():
    try:
        query = request.args.get('query')
        if not query or len(query) < 2:
            return jsonify({
                'success': False,
                'message': 'Query must be at least 2 characters'
            }), 400

        # Case-insensitive substring search in mongoengine
        instruments = Instrument.objects(
            Q(name__icontains=query) | Q(symbol__icontains=query)
        ).only('id', 'name', 'symbol', 'token', 'exch_seg', 'instrumenttype', 'expiry').limit(100)

        # Sort: EQ (or empty) first, then FUT, then OPT, then others
        def get_rank(inst_type):
            if inst_type == 'EQ' or not inst_type:
                return 1
            if inst_type in ['FUTSTK', 'FUTIDX']:
                return 2
            if inst_type in ['OPTSTK', 'OPTIDX']:
                return 3
            return 4

        def sort_key(inst):
            rank = get_rank(inst.instrumenttype)
            symbol = inst.symbol or ""
            return (rank, symbol)

        sorted_instruments = sorted(list(instruments), key=sort_key)

        # Serialize results
        data = []
        for inst in sorted_instruments:
            data.append({
                '_id': str(inst.id),
                'name': inst.name,
                'symbol': inst.symbol,
                'token': inst.token,
                'exch_seg': inst.exch_seg,
                'instrumenttype': inst.instrumenttype,
                'expiry': inst.expiry
            })

        return jsonify({
            'success': True,
            'data': data
        })
    except Exception as error:
        print('Search Error:', error)
        return jsonify({
            'success': False,
            'message': 'Search failed',
            'error': str(error)
        }), 500
