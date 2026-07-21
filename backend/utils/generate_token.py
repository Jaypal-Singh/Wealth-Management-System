import jwt
import datetime
import os

def generate_token(user_id):
    payload = {
        'id': str(user_id),
        'exp': datetime.datetime.utcnow() + datetime.timedelta(days=30)
    }
    return jwt.encode(payload, os.getenv("JWT_SECRET", "jwt_secret"), algorithm="HS256")
