import datetime
import pytz
from utils.logger import create_logger

logger = create_logger('MarketHours')

MARKET_CONFIG = {
    'timezone': 'Asia/Kolkata',
    'openHour': 9,
    'openMinute': 15,
    'closeHour': 15,
    'closeMinute': 30,
    'tradingDays': [0, 1, 2, 3, 4]  # Monday (0) to Friday (4)
}

def is_market_open():
    tz = pytz.timezone(MARKET_CONFIG['timezone'])
    ist_time = datetime.datetime.now(tz)

    day_of_week = ist_time.weekday()
    if day_of_week not in MARKET_CONFIG['tradingDays']:
        logger.debug('Market closed: Weekend (IST)')
        return False

    hours = ist_time.hour
    minutes = ist_time.minute
    current_time_in_minutes = hours * 60 + minutes

    market_open_time = MARKET_CONFIG['openHour'] * 60 + MARKET_CONFIG['openMinute']
    market_close_time = MARKET_CONFIG['closeHour'] * 60 + MARKET_CONFIG['closeMinute']

    is_open = market_open_time <= current_time_in_minutes <= market_close_time

    logger.debug(f"Market status check (IST): {'OPEN' if is_open else 'CLOSED'} | IST Time: {hours}:{minutes}")

    return is_open

def get_market_status():
    is_open = is_market_open()
    tz = pytz.timezone(MARKET_CONFIG['timezone'])
    ist_time = datetime.datetime.now(tz)

    return {
        'isOpen': is_open,
        'currentTime': ist_time.strftime('%I:%M:%S %p'),
        'marketHours': '9:15 AM - 3:30 PM',
        'tradingDays': 'Monday to Friday',
        'nextMarketOpen': None if is_open else get_next_market_open()
    }

def get_next_market_open():
    tz = pytz.timezone(MARKET_CONFIG['timezone'])
    now = datetime.datetime.now(tz)
    next_open = now

    current_minutes = now.hour * 60 + now.minute
    close_minutes = MARKET_CONFIG['closeHour'] * 60 + MARKET_CONFIG['closeMinute']

    if current_minutes > close_minutes or now.weekday() not in MARKET_CONFIG['tradingDays']:
        days_to_add = 1
        next_day = (now.weekday() + days_to_add) % 7

        while next_day not in MARKET_CONFIG['tradingDays']:
            days_to_add += 1
            next_day = (now.weekday() + days_to_add) % 7

        next_open = now + datetime.timedelta(days=days_to_add)

    next_open = next_open.replace(
        hour=MARKET_CONFIG['openHour'], 
        minute=MARKET_CONFIG['openMinute'], 
        second=0, 
        microsecond=0
    )

    return next_open.strftime('%d %b %Y, %I:%M %p')

def is_pre_market():
    tz = pytz.timezone(MARKET_CONFIG['timezone'])
    ist_time = datetime.datetime.now(tz)

    if ist_time.weekday() not in MARKET_CONFIG['tradingDays']:
        return False

    current_minutes = ist_time.hour * 60 + ist_time.minute
    pre_market_start = 9 * 60
    market_open = MARKET_CONFIG['openHour'] * 60 + MARKET_CONFIG['openMinute']

    return pre_market_start <= current_minutes < market_open
