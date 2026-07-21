from mongoengine import Document, StringField, FloatField, DateTimeField
import datetime
from constants.technical_analysis import PCR_BULLISH_MIN, PCR_BEARISH_MAX, OI_SNAPSHOT_TTL_SECONDS

class OiSnapshot(Document):
    token = StringField(required=True)
    candle_timestamp = StringField(required=True)
    oi = FloatField(required=True)
    ltp = FloatField(required=True)
    updatedAt = DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        'collection': 'oi_snapshots',
        'indexes': [
            {'fields': ['token', 'candle_timestamp'], 'unique': True},
            {'fields': ['updatedAt'], 'expireAfterSeconds': OI_SNAPSHOT_TTL_SECONDS}  # Auto-expire snapshots
        ],
        'strict': False
    }

def update_oi_snapshots(quotes, candle_timestamp):
    """
    Saves or updates the snapshots of open interest (oi) and last traded price (ltp)
    for all provided quotes in bulk for a specific candle boundary timestamp.
    """
    if not candle_timestamp:
        return

    from pymongo import ReplaceOne
    operations = []
    now = datetime.datetime.utcnow()
    
    for q in quotes:
        token = q.get('token')
        oi = float(q.get('oi') or 0.0)
        ltp = float(q.get('ltp') or 0.0)
        if not token:
            continue
            
        operations.append(ReplaceOne(
            {'token': token, 'candle_timestamp': candle_timestamp},
            {
                'token': token,
                'candle_timestamp': candle_timestamp,
                'oi': oi,
                'ltp': ltp,
                'updatedAt': now
            },
            upsert=True
        ))
        
    if operations:
        try:
            OiSnapshot._get_collection().bulk_write(operations, ordered=False)
        except Exception as e:
            print(f"Error bulk writing OI snapshots for {candle_timestamp}: {e}")

def classify_oi_buildup(price_change, oi_change):
    """
    Determine the OI buildup pattern based on price change and open interest change.
    - Long Buildup: Price ↑, OI ↑
    - Short Buildup: Price ↓, OI ↑
    - Long Unwinding: Price ↓, OI ↓
    - Short Covering: Price ↑, OI ↓
    """
    if price_change > 0 and oi_change > 0:
        return "Long Buildup"
    elif price_change < 0 and oi_change > 0:
        return "Short Buildup"
    elif price_change < 0 and oi_change < 0:
        return "Long Unwinding"
    elif price_change > 0 and oi_change < 0:
        return "Short Covering"
    else:
        return "Neutral"

def check_oi_confirmation(bias, ce_buildup, pe_buildup):
    """
    Confirm signal using ATM strike options buildup pattern:
    - Bullish confirmed = Call (CE) me Long Buildup, YA Put (PE) me Short Covering
    - Bearish confirmed = Put (PE) me Long Buildup, YA Call (CE) me Short Covering
    """
    if bias == "bullish":
        if ce_buildup == "Long Buildup" or pe_buildup == "Short Covering":
            return True
    elif bias == "bearish":
        if pe_buildup == "Long Buildup" or ce_buildup == "Short Covering":
            return True
            
    return False

def calculate_pcr(quotes, option_tokens):
    """
    Calculate PCR = Sum of Put OI / Sum of Call OI.
    """
    quote_map = {q['token']: q for q in quotes}
    total_call_oi = 0
    total_put_oi = 0
    
    for opt in option_tokens:
        q = quote_map.get(opt['token'])
        if not q:
            continue
        oi = q.get('oi', 0)
        
        # Check if CE or PE from symbol
        symbol = opt.get('symbol', '')
        if symbol.endswith('CE'):
            total_call_oi += oi
        elif symbol.endswith('PE'):
            total_put_oi += oi
            
    pcr = total_put_oi / total_call_oi if total_call_oi > 0 else 0.0
    return pcr, total_call_oi, total_put_oi

def check_pcr_sanity(bias, pcr):
    """
    Verify PCR is sane and not overextended:
    - PCR < 0.7 aur bias bullish -> trade skip (caution)
    - PCR > 1.3 aur bias bearish -> trade skip (caution)
    """
    if bias == "bullish" and pcr < PCR_BULLISH_MIN:
        return False
    if bias == "bearish" and pcr > PCR_BEARISH_MAX:
        return False
        
    return True
