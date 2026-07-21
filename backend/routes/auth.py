from flask import Blueprint, request, jsonify, g
from models.user import User
from utils.generate_token import generate_token
from middleware.auth_middleware import protect

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/signup', methods=['POST'])
def register_user():
    try:
        data = request.get_json() or {}
        name = data.get('name')
        email = data.get('email')
        password = data.get('password')

        if not name or not email or not password:
            return jsonify({'message': 'Please enter all fields'}), 400

        user_exists = User.objects(email=email).first()
        if user_exists:
            return jsonify({'message': 'User already exists'}), 400

        user = User(name=name, email=email, password=password)
        user.save()

        return jsonify({
            '_id': str(user.id),
            'name': user.name,
            'email': user.email,
            'profilePic': user.profilePic,
            'tradingBalance': user.tradingBalance,
            'token': generate_token(user.id)
        }), 201
    except Exception as e:
        return jsonify({'message': str(e)}), 500

@auth_bp.route('/login', methods=['POST'])
def auth_user():
    try:
        data = request.get_json() or {}
        email = data.get('email')
        password = data.get('password')

        if not email or not password:
            return jsonify({'message': 'Email and password are required'}), 400

        user = User.objects(email=email).first()
        if user and user.match_password(password):
            return jsonify({
                '_id': str(user.id),
                'name': user.name,
                'email': user.email,
                'profilePic': user.profilePic,
                'tradingBalance': user.tradingBalance,
                'token': generate_token(user.id)
            })
        else:
            return jsonify({'message': 'Invalid email or password'}), 401
    except Exception as e:
        return jsonify({'message': str(e)}), 500

@auth_bp.route('/profile', methods=['GET'])
@protect
def get_user_profile():
    try:
        user = g.user
        return jsonify({
            '_id': str(user.id),
            'name': user.name,
            'email': user.email,
            'profilePic': user.profilePic,
            'tradingBalance': user.tradingBalance
        })
    except Exception as e:
        return jsonify({'message': str(e)}), 500

@auth_bp.route('/profile', methods=['PUT'])
@protect
def update_user_profile():
    try:
        user = User.objects(id=g.user.id).first()
        if not user:
            return jsonify({'message': 'User not found'}), 404

        data = request.get_json() or {}
        user.name = data.get('name') or user.name
        user.email = data.get('email') or user.email
        
        if 'profilePic' in data:
            user.profilePic = data['profilePic']
            
        if 'password' in data and data['password']:
            user.password = data['password']

        user.save()

        return jsonify({
            '_id': str(user.id),
            'name': user.name,
            'email': user.email,
            'profilePic': user.profilePic,
            'tradingBalance': user.tradingBalance,
            'token': generate_token(user.id)
        })
    except Exception as e:
        return jsonify({'message': str(e)}), 500

@auth_bp.route('/profile/balance', methods=['PUT'])
@protect
def update_user_balance():
    try:
        user = User.objects(id=g.user.id).first()
        if not user:
            return jsonify({'message': 'User not found'}), 404

        data = request.get_json() or {}
        action = data.get('action')
        amount = data.get('amount')

        if amount is None or not isinstance(amount, (int, float)) or amount <= 0:
            return jsonify({'message': 'Invalid amount'}), 400

        if action == 'add':
            user.tradingBalance += float(amount)
        elif action == 'withdraw':
            if amount > user.tradingBalance:
                return jsonify({'message': 'Insufficient funds'}), 400
            user.tradingBalance -= float(amount)
        else:
            return jsonify({'message': 'Invalid action'}), 400

        user.save()

        return jsonify({
            '_id': str(user.id),
            'name': user.name,
            'email': user.email,
            'profilePic': user.profilePic,
            'tradingBalance': user.tradingBalance,
            'token': generate_token(user.id)
        })
    except Exception as e:
        return jsonify({'message': str(e)}), 500
