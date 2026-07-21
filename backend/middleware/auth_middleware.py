from functools import wraps
from flask import request, jsonify, g
import jwt
import os
from models.user import User

def protect(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        auth_header = request.headers.get('Authorization')
        
        if auth_header and auth_header.startswith('Bearer '):
            try:
                token = auth_header.split(' ')[1]
                decoded = jwt.decode(token, os.getenv("JWT_SECRET", "jwt_secret"), algorithms=["HS256"])
                user_id = decoded.get('id')
                
                # Fetch user excluding password
                user = User.objects(id=user_id).exclude('password').first()
                if not user:
                    return jsonify({'message': 'Not authorized, user not found'}), 401
                    
                g.user = user
            except jwt.ExpiredSignatureError:
                return jsonify({'message': 'Not authorized, token expired'}), 401
            except jwt.InvalidTokenError:
                return jsonify({'message': 'Not authorized, token failed'}), 401
        
        if not token:
            return jsonify({'message': 'Not authorized, no token'}), 401
            
        return f(*args, **kwargs)
        
    return decorated
