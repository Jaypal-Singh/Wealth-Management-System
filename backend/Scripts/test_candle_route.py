import sys
import os
import requests
import jwt
import datetime

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from config.db import connect_db
from models.user import User

def main():
    connect_db()
    user = User.objects.first()
    if not user:
        print("No user found in DB")
        sys.exit(1)

    # Generate a JWT token for the user
    token = jwt.encode(
        {'id': str(user.id), 'exp': datetime.datetime.utcnow() + datetime.timedelta(days=1)},
        os.getenv('JWT_SECRET'),
        algorithm='HS256'
    )

    # Call candle endpoint
    headers = {'Authorization': f'Bearer {token}'}
    payload = {
        'exchange': 'NSE',
        'symboltoken': '99926000',
        'interval': 'FIVE_MINUTE',
        'fromdate': '2026-07-09 09:15',
        'todate': '2026-07-09 15:30'
    }
    
    print("Calling candle endpoint http://localhost:5000/api/stock/candle ...")
    res = requests.post('http://localhost:5000/api/stock/candle', json=payload, headers=headers)
    print("Status:", res.status_code)
    if res.status_code == 200:
        data = res.json()
        print("Data length:", len(data))
        if data:
            print("First candle:", data[0])
            print("Last candle:", data[-1])
    else:
        print("Response:", res.text)

if __name__ == "__main__":
    main()
