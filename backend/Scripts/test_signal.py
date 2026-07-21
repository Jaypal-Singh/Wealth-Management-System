import sys
import os
import datetime

# Add the parent directory (backend) to the Python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from config.db import connect_db
from models.instrument import Instrument
from signals.signal_engine import run_phase1_engine
from routes.angel import get_session_credentials
from services.angel_one_rest_api import rest_api

def main():
    # 1. Connect to DB
    connect_db()
    
    # 2. Authenticate with Angel One
    print("Authenticating with Angel One...")
    try:
        credentials = get_session_credentials()
        rest_api.initialize(credentials)
        print("SUCCESS: Angel One authentication successful!")
    except Exception as e:
        print(f"ERROR: Angel One authentication failed: {e}")
        print("Note: Running with dummy credentials or using offline data might not work.")
        return

    # 3. Find a valid active expiry date for NIFTY
    name = "NIFTY"
    print(f"Finding expiries for {name}...")
    
    expiries = Instrument.objects(
        name=name,
        instrumenttype='OPTIDX'
    ).distinct('expiry')
    
    if not expiries:
        print(f"ERROR: No options found for {name}")
        return
        
    # Filter expiries that are in the future or today
    today = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    valid_expiries = []
    for exp_str in expiries:
        if not exp_str or len(exp_str) < 9:
            continue
        try:
            exp_date = datetime.datetime.strptime(exp_str, '%d%b%Y')
            if exp_date >= today:
                valid_expiries.append((exp_date, exp_str))
        except Exception:
            pass
            
    if not valid_expiries:
        print(f"ERROR: No active future expiries found in DB for {name}")
        return
        
    # Sort and pick the closest expiry
    valid_expiries.sort()
    chosen_expiry_str = valid_expiries[0][1]
    print(f"Selected closest expiry: {chosen_expiry_str}")
    
    # 4. Run Phase 1 Strategy Engine
    try:
        print("Running Phase 1 Strategy Engine...")
        result = run_phase1_engine(name, chosen_expiry_str, interval='FIVE_MINUTE')
        
        print("\n" + "="*40)
        print("PHASE 1 STRATEGY RESULTS")
        print("="*40)
        import json
        print(json.dumps(result, indent=4))
        print("="*40)
        
    except Exception as err:
        print(f"ERROR: Error running Phase 1 Strategy: {err}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
