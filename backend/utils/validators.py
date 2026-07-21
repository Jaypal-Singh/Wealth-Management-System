import re
from config.exchanges_config import is_exchange_supported
from constants.subscription_modes import SUBSCRIPTION_MODES

def is_valid_token(token):
    if not token:
        return False
    token_str = str(token).strip()
    return len(token_str) > 0 and re.match(r'^\d+$', token_str) is not None

def is_valid_stock_object(stock):
    if not stock or not isinstance(stock, dict):
        return False
    
    if not is_valid_token(stock.get('token')):
        return False
        
    exch = stock.get('exch_seg') or stock.get('exchange')
    if not exch or not is_exchange_supported(exch):
        return False
        
    return True

def is_valid_mode(mode):
    return mode in SUBSCRIPTION_MODES.values()

def validate_subscription_request(request):
    errors = []
    if not request or not isinstance(request, dict):
        errors.append('Request must be an object')
        return {'valid': False, 'errors': errors}
        
    tokens = request.get('tokens')
    if not tokens or not isinstance(tokens, list):
        errors.append('Tokens must be an array')
    elif len(tokens) == 0:
        errors.append('Tokens array cannot be empty')
        
    mode = request.get('mode')
    if mode is not None and not is_valid_mode(mode):
        errors.append(f"Invalid mode: {mode}. Must be 1, 2, or 3")
        
    return {
        'valid': len(errors) == 0,
        'errors': errors
    }

def normalize_stock_tokens(stocks):
    if not isinstance(stocks, list):
        return []
        
    normalized = []
    for stock in stocks:
        if isinstance(stock, dict):
            if is_valid_stock_object(stock):
                normalized.append({
                    'token': str(stock['token']).strip(),
                    'exch_seg': stock.get('exch_seg') or stock.get('exchange') or 'NSE',
                    'symbol': stock.get('symbol') or stock.get('name') or '',
                    'instrumenttype': stock.get('instrumenttype') or ''
                })
        elif is_valid_token(stock):
            normalized.append({
                'token': str(stock).strip(),
                'exch_seg': 'NSE',
                'symbol': '',
                'instrumenttype': ''
            })
            
    return normalized
