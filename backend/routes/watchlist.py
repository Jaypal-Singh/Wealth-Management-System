from flask import Blueprint, request, jsonify, g
from models.user import User
from models.watchlist import Watchlist
from models.instrument import Instrument
from middleware.auth_middleware import protect

watchlist_bp = Blueprint('watchlist', __name__)

def serialize_instrument(inst):
    if not inst:
        return None
    return {
        '_id': str(inst.id),
        'token': inst.token,
        'symbol': inst.symbol,
        'name': inst.name,
        'expiry': inst.expiry,
        'strike': inst.strike,
        'lotsize': inst.lotsize,
        'instrumenttype': inst.instrumenttype,
        'exch_seg': inst.exch_seg,
        'tick_size': inst.tick_size
    }

def serialize_watchlist(wl):
    stocks = []
    for stock in wl.stocks:
        try:
            if stock and stock.id:
                stocks.append(serialize_instrument(stock))
        except Exception:
            pass
            
    return {
        '_id': str(wl.id),
        'user': str(wl.user.id),
        'name': wl.name,
        'stocks': stocks,
        'createdAt': wl.createdAt.isoformat() if wl.createdAt else None,
        'updatedAt': wl.updatedAt.isoformat() if wl.updatedAt else None
    }

# Create a new named watchlist
@watchlist_bp.route('/createWatchlist', methods=['POST'])
@protect
def create_watchlist():
    try:
        data = request.get_json() or {}
        name = data.get('name')
        user_id = g.user.id

        if not name:
            return jsonify({'message': 'Watchlist name is required'}), 400

        existing = Watchlist.objects(user=user_id, name=name).first()
        if existing:
            return jsonify({'message': 'Watchlist with this name already exists'}), 400

        watchlist = Watchlist(user=user_id, name=name, stocks=[])
        watchlist.save()
        
        return jsonify(serialize_watchlist(watchlist)), 201
    except Exception as e:
        return jsonify({'message': str(e)}), 500

# Get all watchlists (fully populated)
@watchlist_bp.route('/getAllWatchlists', methods=['GET'])
@protect
def get_all_watchlists():
    try:
        user_id = g.user.id
        # Mongoengine automatically loads references, select_related resolves them efficiently
        watchlists = Watchlist.objects(user=user_id).select_related()
        return jsonify([serialize_watchlist(wl) for wl in watchlists])
    except Exception as e:
        return jsonify({'message': str(e)}), 500

# Add to watchlist (supports stockId, watchlistId/watchlistName)
@watchlist_bp.route('/addToWatchlist', methods=['POST'])
@protect
def add_to_watchlist():
    try:
        data = request.get_json() or {}
        stock_id = data.get('stockId')
        watchlist_id = data.get('watchlistId')
        watchlist_name = data.get('watchlistName')
        user_id = g.user.id

        if not stock_id:
            return jsonify({'message': 'stockId is required'}), 400

        # Find target watchlist
        watchlist = None
        if watchlist_id:
            watchlist = Watchlist.objects(id=watchlist_id, user=user_id).first()
        elif watchlist_name:
            watchlist = Watchlist.objects(name=watchlist_name, user=user_id).first()
        else:
            # Default logic: get first watchlist or create a default "mywatchlist"
            watchlist = Watchlist.objects(user=user_id).first()
            if not watchlist:
                inst = Instrument.objects(id=stock_id).first()
                if not inst:
                    return jsonify({'message': 'Stock instrument not found'}), 404
                watchlist = Watchlist(user=user_id, name='mywatchlist', stocks=[inst])
                watchlist.save()
                return jsonify(serialize_watchlist(watchlist)), 201

        if not watchlist:
            return jsonify({'message': 'Watchlist not found'}), 404

        inst = Instrument.objects(id=stock_id).first()
        if not inst:
            return jsonify({'message': 'Stock instrument not found'}), 404

        # Check if already exists in list (using OID comparison, handling broken references)
        exists = False
        for s in watchlist.stocks:
            try:
                if s and str(s.id) == str(inst.id):
                    exists = True
                    break
            except Exception:
                pass

        if exists:
            return jsonify({'message': 'Stock already in watchlist'}), 400

        # Prepend to stocks
        watchlist.stocks.insert(0, inst)
        watchlist.save()

        return jsonify(serialize_watchlist(watchlist)), 201
    except Exception as e:
        return jsonify({'message': str(e)}), 500

# Add to watchlist by instrument token
@watchlist_bp.route('/addByToken', methods=['POST'])
@protect
def add_by_token():
    try:
        data = request.get_json() or {}
        token = data.get('token')
        watchlist_name = data.get('watchlistName')
        user_id = g.user.id

        if not token:
            return jsonify({'success': False, 'message': 'token is required'}), 400

        instrument = Instrument.objects(token=str(token)).first()
        if not instrument:
            return jsonify({'success': False, 'message': f"Instrument not found for token: {token}"}), 404

        watchlist = None
        if watchlist_name:
            watchlist = Watchlist.objects(user=user_id, name=watchlist_name).first()
        
        if not watchlist:
            watchlist = Watchlist.objects(user=user_id).first()
            
        if not watchlist:
            # Create a Default Watchlist if none exists
            watchlist = Watchlist(user=user_id, name='Default Watchlist', stocks=[])
            watchlist.save()

        exists = False
        for s in watchlist.stocks:
            try:
                if s and str(s.id) == str(instrument.id):
                    exists = True
                    break
            except Exception:
                pass

        if exists:
            return jsonify({'success': False, 'message': 'Already in watchlist'}), 200

        watchlist.stocks.insert(0, instrument)
        watchlist.save()

        return jsonify({'success': True, 'message': f"{instrument.symbol} added to {watchlist.name}"}), 201
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

# Remove from watchlist by instrument token
@watchlist_bp.route('/removeByToken', methods=['POST'])
@protect
def remove_by_token():
    try:
        data = request.get_json() or {}
        token = data.get('token')
        watchlist_name = data.get('watchlistName')
        user_id = g.user.id

        if not token:
            return jsonify({'success': False, 'message': 'token is required'}), 400

        instrument = Instrument.objects(token=str(token)).first()
        if not instrument:
            return jsonify({'success': False, 'message': f"Instrument not found for token: {token}"}), 404

        if watchlist_name:
            watchlist = Watchlist.objects(user=user_id, name=watchlist_name).first()
            if watchlist:
                valid_stocks = []
                for s in watchlist.stocks:
                    try:
                        if s and str(s.id) != str(instrument.id):
                            valid_stocks.append(s)
                    except Exception:
                        pass
                watchlist.stocks = valid_stocks
                watchlist.save()
                return jsonify({'success': True, 'message': f"{instrument.symbol} removed from {watchlist.name}"})
        else:
            # Remove from all watchlists of this user
            watchlists = Watchlist.objects(user=user_id)
            for wl in watchlists:
                original_len = len(wl.stocks)
                valid_stocks = []
                for s in wl.stocks:
                    try:
                        if s and str(s.id) != str(instrument.id):
                            valid_stocks.append(s)
                    except Exception:
                        pass
                wl.stocks = valid_stocks
                if len(wl.stocks) != original_len:
                    wl.save()
            return jsonify({'success': True, 'message': f"{instrument.symbol} removed from all watchlists"})

        return jsonify({'success': False, 'message': 'Watchlist not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

# Remove from watchlist by stock ID
@watchlist_bp.route('/removeFromWatchlist/<stock_id>', methods=['DELETE'])
@protect
def remove_from_watchlist(stock_id):
    try:
        watchlist_id = request.args.get('watchlistId')
        watchlist_name = request.args.get('watchlistName')
        user_id = g.user.id

        if watchlist_id:
            watchlist = Watchlist.objects(id=watchlist_id, user=user_id).first()
        elif watchlist_name:
            watchlist = Watchlist.objects(name=watchlist_name, user=user_id).first()
        else:
            # Remove from ALL watchlists of this user containing the stock
            watchlists = Watchlist.objects(user=user_id)
            for wl in watchlists:
                valid_stocks = []
                for s in wl.stocks:
                    try:
                        if s and str(s.id) != str(stock_id):
                            valid_stocks.append(s)
                    except Exception:
                        pass
                wl.stocks = valid_stocks
                wl.save()
            return jsonify({'message': 'Removed from all lists'})

        if watchlist:
            valid_stocks = []
            for s in watchlist.stocks:
                try:
                    if s and str(s.id) != str(stock_id):
                        valid_stocks.append(s)
                except Exception:
                    pass
            watchlist.stocks = valid_stocks
            watchlist.save()
            
            # Reload to return the updated list of stocks
            updated = Watchlist.objects(id=watchlist.id).first()
            stocks_data = []
            for s in updated.stocks:
                try:
                    if s:
                        stocks_data.append(serialize_instrument(s))
                except Exception:
                    pass
            return jsonify(stocks_data)

        return jsonify({'message': 'Watchlist not found'}), 404
    except Exception as e:
        return jsonify({'message': str(e)}), 500

# Delete a watchlist by ID
@watchlist_bp.route('/deleteWatchlist/<wl_id>', methods=['DELETE'])
@protect
def delete_watchlist(wl_id):
    try:
        user_id = g.user.id
        watchlist = Watchlist.objects(id=wl_id, user=user_id).first()
        if not watchlist:
            return jsonify({'message': 'Watchlist not found'}), 404

        watchlist.delete()
        return jsonify({'message': 'Watchlist deleted successfully'})
    except Exception as e:
        return jsonify({'message': str(e)}), 500

# Rename a watchlist
@watchlist_bp.route('/renameWatchlist/<wl_id>', methods=['PUT'])
@protect
def rename_watchlist(wl_id):
    try:
        data = request.get_json() or {}
        new_name = data.get('name')
        user_id = g.user.id

        if not new_name:
            return jsonify({'message': 'Watchlist name is required'}), 400

        # Check if new name already exists
        existing = Watchlist.objects(user=user_id, name=new_name).first()
        if existing and str(existing.id) != str(wl_id):
            return jsonify({'message': 'Watchlist with this name already exists'}), 400

        watchlist = Watchlist.objects(id=wl_id, user=user_id).first()
        if not watchlist:
            return jsonify({'message': 'Watchlist not found'}), 404

        watchlist.name = new_name
        watchlist.save()

        return jsonify(serialize_watchlist(watchlist))
    except Exception as e:
        return jsonify({'message': str(e)}), 500

# Get specific watchlist by name (placed LAST as it is a wildcard)
@watchlist_bp.route('/<name>', methods=['GET'])
@protect
def get_watchlist_by_name(name):
    try:
        user_id = g.user.id
        watchlist = Watchlist.objects(user=user_id, name=name).first()

        if not watchlist:
            return jsonify({'message': 'Watchlist not found'}), 404

        stocks_data = []
        for s in watchlist.stocks:
            try:
                if s and s.id:
                    stocks_data.append(serialize_instrument(s))
            except Exception as e:
                print(f"Skipping broken instrument reference in watchlist '{name}': {e}")

        return jsonify(stocks_data)
    except Exception as e:
        return jsonify({'message': str(e)}), 500
