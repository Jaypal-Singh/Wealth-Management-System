# Subscription Mode Constants for Angel One WebSocket

SUBSCRIPTION_MODES = {
    'LTP': 1,         # Last Traded Price only (fastest, least data)
    'QUOTE': 2,       # LTP + OHLC + Volume (standard)
    'SNAP_QUOTE': 3   # Full market depth + order book (most data)
}

MODE_DESCRIPTIONS = {
    1: 'LTP Only - Fast updates for watchlist',
    2: 'Quote Mode - OHLC + Volume',
    3: 'Snap Quote - Full market depth'
}

MODE_DATA_SIZE = {
    1: 8,     # bytes - Token + LTP
    2: 32,    # bytes - Token + LTP + OHLC + Volume
    3: None   # variable - Full depth data
}

def get_recommended_mode(use_case):
    recommendations = {
        'watchlist': SUBSCRIPTION_MODES['LTP'],
        'chart': SUBSCRIPTION_MODES['QUOTE'],
        'orderbook': SUBSCRIPTION_MODES['SNAP_QUOTE'],
        'detailed': SUBSCRIPTION_MODES['QUOTE'],
        'trading': SUBSCRIPTION_MODES['QUOTE']
    }
    return recommendations.get(use_case, SUBSCRIPTION_MODES['QUOTE'])
