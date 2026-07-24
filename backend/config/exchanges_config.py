EXCHANGES = {
    'NSE': {
        'code': 'nse_cm',
        'typeId': 1,
        'name': 'NSE Cash Market',
        'description': 'National Stock Exchange - Cash/Equity',
        'defaultMode': 2
    },
    'NFO': {
        'code': 'nse_fo',
        'typeId': 2,
        'name': 'NSE Futures & Options',
        'description': 'NSE F&O Derivatives',
        'defaultMode': 2
    },
    'BSE': {
        'code': 'bse_cm',
        'typeId': 3,
        'name': 'BSE Cash Market',
        'description': 'Bombay Stock Exchange - Cash',
        'defaultMode': 2
    },
    'BSE_FO': {
        'code': 'bse_fo',
        'typeId': 4,
        'name': 'BSE Futures & Options',
        'description': 'BSE F&O Derivatives',
        'defaultMode': 2
    },
    'MCX': {
        'code': 'mcx_fo',
        'typeId': 5,
        'name': 'MCX Commodity',
        'description': 'Multi Commodity Exchange',
        'defaultMode': 2
    },
    'NCX': {
        'code': 'ncx_fo',
        'typeId': 7,
        'name': 'NCX Commodity',
        'description': 'National Commodity Exchange',
        'defaultMode': 2
    },
    'CDS': {
        'code': 'cds_fo',
        'typeId': 13,
        'name': 'Currency Derivatives',
        'description': 'Currency Derivatives Segment',
        'defaultMode': 2
    }
}

def get_exchange_config(exch_seg):
    if not exch_seg:
        return None
    
    normalized_seg = str(exch_seg).upper().strip()
    
    if normalized_seg in EXCHANGES:
        return EXCHANGES[normalized_seg]
        
    variations = {
        'NSE_CM': 'NSE',
        'NSE_FO': 'NFO',
        'BSE_CM': 'BSE',
        'BSE_FO': 'BSE_FO',
        'BFO': 'BSE_FO',
        'MCX_FO': 'MCX',
        'NCX_FO': 'NCX',
        'CDS_FO': 'CDS'
    }
    
    target = variations.get(normalized_seg)
    if target:
        return EXCHANGES[target]
        
    return None

def get_exchange_type_id(exch_seg):
    config = get_exchange_config(exch_seg)
    return config['typeId'] if config else None

def is_exchange_supported(exch_seg):
    return get_exchange_config(exch_seg) is not None
