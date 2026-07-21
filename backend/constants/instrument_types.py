# Instrument Type Constants

INSTRUMENT_TYPES = {
    'EQUITY': '',           # Equity/Cash stocks
    'FUTSTK': 'FUTSTK',    # Futures - Stock
    'OPTSTK': 'OPTSTK',    # Options - Stock
    'FUTIDX': 'FUTIDX',    # Futures - Index
    'OPTIDX': 'OPTIDX',    # Options - Index
    'INDEX': 'INDEX',       # Index
    'FUTCUR': 'FUTCUR',    # Futures - Currency
    'OPTCUR': 'OPTCUR',    # Options - Currency
    'FUTCOM': 'FUTCOM',    # Futures - Commodity
    'AMXIDX': 'AMXIDX',
    'COMDTY': 'COMDTY',
    'FUTBAS': 'FUTBAS',
    'FUTBLN': 'FUTBLN',
    'FUTENR': 'FUTENR',
    'FUTIRC': 'FUTIRC',
    'FUTIRT': 'FUTIRT',
    'OPTBLN': 'OPTBLN',
    'OPTFUT': 'OPTFUT',
    'OPTIRC': 'OPTIRC',
    'UNDCUR': 'UNDCUR',
    'UNDIRC': 'UNDIRC',
    'UNDIRD': 'UNDIRD',
    'UNDIRT': 'UNDIRT'
}

INSTRUMENT_CATEGORIES = {
    'FUTURES': ['FUTSTK', 'FUTIDX', 'FUTCUR', 'FUTCOM', 'FUTBAS', 'FUTBLN', 'FUTENR', 'FUTIRC', 'FUTIRT'],
    'OPTIONS': ['OPTSTK', 'OPTIDX', 'OPTCUR', 'OPTBLN', 'OPTFUT', 'OPTIRC'],
    'EQUITY': ['', 'EQUITY'],
    'INDEX': ['INDEX', 'AMXIDX'],
    'COMMODITY': ['COMDTY', 'FUTCOM'],
    'CURRENCY': ['FUTCUR', 'OPTCUR', 'UNDCUR', 'UNDIRC', 'UNDIRD', 'UNDIRT']
}

def is_futures(instrument_type):
    return instrument_type in INSTRUMENT_CATEGORIES['FUTURES']

def is_options(instrument_type):
    return instrument_type in INSTRUMENT_CATEGORIES['OPTIONS']

def is_equity(instrument_type):
    return instrument_type in INSTRUMENT_CATEGORIES['EQUITY']
