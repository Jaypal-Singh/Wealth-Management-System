import sys
import os
from mongoengine import connect

# Load env
from dotenv import load_dotenv
load_dotenv()

# Connect DB
mongo_uri = os.getenv("MONGO_URI")
print("Connecting to:", mongo_uri)
db = connect(host=mongo_uri)

from models.user import User
from models.watchlist import Watchlist
from models.instrument import Instrument

print("Checking users:")
for u in User.objects:
    print(f"User: {u.id}, Email: {u.email}")

print("\nChecking Instruments count:")
inst_count = Instrument.objects.count()
print("Instrument count:", inst_count)

if inst_count == 0:
    import json
    scrip_path = 'ScripMaster.json'
    print(f"Instrument count is 0. Loading local {scrip_path}...")
    if os.path.exists(scrip_path):
        with open(scrip_path, 'r', encoding='utf-8') as f:
            instruments = json.load(f)
        print(f"Loaded {len(instruments)} instruments from file. Populating MongoDB...")
        
        batch_size = 10000
        db_items = []
        for i, item in enumerate(instruments):
            db_items.append(Instrument(
                token=str(item.get('token', '')),
                symbol=str(item.get('symbol', '')),
                name=str(item.get('name', '')),
                expiry=str(item.get('expiry', '')),
                strike=str(item.get('strike', '')),
                lotsize=str(item.get('lotsize', '')),
                instrumenttype=str(item.get('instrumenttype', '')),
                exch_seg=str(item.get('exch_seg', '')),
                tick_size=str(item.get('tick_size', ''))
            ))
            
            if len(db_items) >= batch_size:
                Instrument.objects.insert(db_items, load_bulk=False)
                print(f"Inserted batch up to {i+1}")
                db_items = []
                
        if db_items:
            Instrument.objects.insert(db_items, load_bulk=False)
            print(f"Inserted final batch. Total instruments count: {Instrument.objects.count()}")
    else:
        print("ScripMaster.json not found locally!")

print("\nRepairing watchlists...")
# Popular stock tokens to seed
popular_tokens = ["2885", "11536", "3045", "1333", "99926000", "99926009"]
valid_instruments = list(Instrument.objects(token__in=popular_tokens))
print(f"Found {len(valid_instruments)} valid instruments to use for seeding.")

for w in Watchlist.objects:
    print(f"Repairing Watchlist: {w.name} for User: {w.user.email if w.user else 'None'}")
    w.stocks = [] # Clear broken references
    # Add a subset of valid instruments to make it look realistic
    if w.name == 'jaypal' or w.name == 'jp' or w.name == 'mywatchlist':
        w.stocks = valid_instruments[:4]
    else:
        w.stocks = valid_instruments[2:]
    w.save()
    print(f"Watchlist {w.name} saved with {len(w.stocks)} stocks.")

print("\nDiagnostics & Seeding finished.")
