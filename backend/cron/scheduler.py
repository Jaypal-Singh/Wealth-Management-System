import time
import requests
import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from pytz import timezone
from models.instrument import Instrument
from models.order import Order
from models.user import User
from utils.logger import create_logger

cron_logger = create_logger('CronJobs')

def fetch_instruments():
    try:
        cron_logger.info("Starting Scheduled Instrument Data Fetch...")
        url = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
        
        cron_logger.info(f"Downloading JSON from {url}...")
        response = requests.get(url, timeout=60)
        
        if response.status_code != 200:
            cron_logger.error(f"Failed to download instruments. HTTP Status: {response.status_code}")
            return
            
        instruments = response.json()
        cron_logger.info(f"Fetched {len(instruments)} instruments.")
        
        if instruments:
            # 1. Update local ScripMaster.json backup file
            try:
                import os
                import json
                scrip_path = os.path.abspath('ScripMaster.json')
                with open(scrip_path, 'w', encoding='utf-8') as f:
                    json.dump(instruments, f)
                cron_logger.success("Updated local ScripMaster.json file.")
            except Exception as file_err:
                cron_logger.warn(f"Failed to save ScripMaster.json locally: {file_err}")

            # 2. Extract & update expiries.json for indices
            try:
                import os
                import json
                indices = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'MIDCPNIFTY', 'SENSEX']
                expiries_data = {}
                for idx_name in indices:
                    idx_expiries = list(set([
                        item.get('expiry') for item in instruments
                        if item.get('name') == idx_name and item.get('instrumenttype') in ['OPTIDX', 'OPTSTK'] and item.get('expiry')
                    ]))
                    expiries_data[idx_name] = sorted(idx_expiries)
                
                exp_path = os.path.abspath('expiries.json')
                with open(exp_path, 'w', encoding='utf-8') as f:
                    json.dump(expiries_data, f, indent=2)
                cron_logger.success("Updated local expiries.json file.")
            except Exception as exp_err:
                cron_logger.warn(f"Failed to update expiries.json: {exp_err}")

            # 3. Update MongoDB Instrument collection
            cron_logger.info("Clearing existing database instruments...")
            Instrument.objects.delete()
            
            cron_logger.info("Inserting new instruments in batches...")
            batch_size = 5000
            
            for i in range(0, len(instruments), batch_size):
                chunk = instruments[i:i + batch_size]
                try:
                    db_items = []
                    for item in chunk:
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
                    
                    Instrument.objects.insert(db_items, load_bulk=False)
                    cron_logger.info(f"Inserted batch {i} to {i + len(chunk)}")
                except Exception as e:
                    cron_logger.error(f"Error inserting batch {i}: {e}")
                    
            cron_logger.success("Data Insertion Complete!")
        else:
            cron_logger.info("No instruments found in response.")
    except Exception as e:
        cron_logger.error(f"Error fetching instruments: {e}")

def execute_order(order, current_price):
    try:
        user = User.objects(id=order.userId.id).first()
        if not user:
            return False

        if order.transactiontype == 'BUY':
            cost = current_price * order.quantity
            if user.tradingBalance < cost:
                cron_logger.warn(f"Insufficient balance to execute BUY order {order.id}")
                order.orderstatus = 'rejected'
                order.message = f"Auto-execute failed: Insufficient balance. Need {cost}, have {user.tradingBalance}"
                order.save()
                return False

            user.tradingBalance -= cost
            user.save()

            order.orderstatus = 'complete'
            order.averagePrice = current_price
            order.filledShares = order.quantity
            order.unfilledShares = 0
            order.message = f"Auto-Executed at {current_price}"
            order.save()

            cron_logger.success(f"Auto-executed pending BUY order {order.id} for {order.tradingsymbol} at {current_price}")
            return True

        elif order.transactiontype == 'SELL':
            revenue = current_price * order.quantity
            user.tradingBalance += revenue
            user.save()

            order.orderstatus = 'complete'
            order.averagePrice = current_price
            order.filledShares = order.quantity
            order.unfilledShares = 0
            order.message = f"Auto-Executed at {current_price}"
            order.save()

            cron_logger.success(f"Auto-executed pending SELL order {order.id} for {order.tradingsymbol} at {current_price}")
            return True
    except Exception as e:
        cron_logger.error(f"Error executing pending order {order.id}: {e}")
        return False

def check_and_execute_pending_orders():
    try:
        # Fast exit if no pending orders exist
        if Order.objects(orderstatus='pending').count() == 0:
            return

        from services.angel_one_rest_api import rest_api
        if not rest_api.is_initialized:
            try:
                from routes.angel import get_session_credentials
                creds = get_session_credentials()
                rest_api.initialize(creds)
            except Exception:
                pass

        if not rest_api.is_initialized:
            return

        pending_orders = list(Order.objects(orderstatus='pending'))
        if not pending_orders:
            return

        unique_tokens = {}
        for order in pending_orders:
            key = f"{order.exchange}_{order.symboltoken}"
            if key not in unique_tokens:
                unique_tokens[key] = {
                    'token': order.symboltoken,
                    'exch_seg': order.exchange
                }

        stocks_to_fetch = list(unique_tokens.values())
        
        try:
            quotes = rest_api.get_quotes(stocks_to_fetch)
        except Exception as e:
            cron_logger.error(f"Failed to fetch quotes for pending orders: {e}")
            return

        if not quotes:
            return

        quote_map = {f"{q['exch_seg']}_{q['token']}": q['ltp'] for q in quotes}

        for order in pending_orders:
            key = f"{order.exchange}_{order.symboltoken}"
            current_price = quote_map.get(key)
            if not current_price:
                continue

            is_stop_loss = order.ordertype in ['STOPLOSS_MARKET', 'STOPLOSS_LIMIT']
            
            if not is_stop_loss:
                if order.transactiontype == 'BUY' and current_price <= order.price:
                    execute_order(order, current_price)
                elif order.transactiontype == 'SELL' and current_price >= order.price:
                    execute_order(order, current_price)
            else:
                trigger = order.triggerprice or order.stoploss or order.price
                if order.transactiontype == 'BUY' and current_price >= trigger:
                    execute_order(order, current_price)
                elif order.transactiontype == 'SELL' and current_price <= trigger:
                    execute_order(order, current_price)
    except Exception as e:
        cron_logger.error(f"Critical Error in Pending Orders Cron: {e}")

def run_auto_square_off():
    cron_logger.info('Auto Square-Off triggered — squaring off all INTRADAY positions...')
    try:
        user_ids = Order.objects(
            orderstatus='complete',
            transactiontype='BUY',
            producttype='INTRADAY'
        ).distinct('userId')
        
        if not user_ids:
            cron_logger.info('Auto Square-Off: No INTRADAY positions found.')
            return

        cron_logger.info(f"Auto Square-Off: Found {len(user_ids)} users with INTRADAY activity.")

        from services.angel_one_rest_api import rest_api
        
        for u_id in user_ids:
            user = User.objects(id=u_id).first()
            if not user:
                continue

            completed_orders = Order.objects(
                userId=u_id,
                orderstatus='complete',
                producttype='INTRADAY'
            )

            position_map = {}
            for order in completed_orders:
                key = order.tradingsymbol
                if key not in position_map:
                    position_map[key] = {
                        'tradingsymbol': order.tradingsymbol,
                        'symboltoken': order.symboltoken,
                        'exchange': order.exchange,
                        'producttype': order.producttype,
                        'buyQty': 0,
                        'sellQty': 0,
                        'buyValue': 0.0
                    }
                
                pos = position_map[key]
                qty = order.filledShares or order.quantity or 0
                avg_price = order.averagePrice or order.price or 0.0

                if order.transactiontype == 'BUY':
                    pos['buyQty'] += qty
                    pos['buyValue'] += qty * avg_price
                else:
                    pos['sellQty'] += qty

            open_positions = []
            for pos in position_map.values():
                net_qty = pos['buyQty'] - pos['sellQty']
                if net_qty > 0:
                    avg_buy_price = pos['buyValue'] / pos['buyQty'] if pos['buyQty'] > 0 else 0.0
                    open_positions.append({
                        **pos,
                        'netQty': net_qty,
                        'avgBuyPrice': avg_buy_price
                    })

            if not open_positions:
                continue

            cron_logger.info(f"User {user.id}: {len(open_positions)} positions to square off.")

            quote_map = {}
            if rest_api.is_initialized:
                try:
                    stocks_to_fetch = [{'token': pos['symboltoken'], 'exch_seg': pos['exchange']} for pos in open_positions]
                    quotes = rest_api.get_quotes(stocks_to_fetch)
                    if quotes:
                        quote_map = {f"{q['exch_seg']}_{q['token']}": q['ltp'] for q in quotes}
                except Exception as quote_err:
                    cron_logger.warn(f"Could not fetch live quotes: {quote_err}")

            total_revenue = 0.0
            for pos in open_positions:
                key = f"{pos['exchange']}_{pos['symboltoken']}"
                live_price = quote_map.get(key) or pos['avgBuyPrice']
                
                try:
                    sell_price = live_price
                    revenue = sell_price * pos['netQty']
                    
                    sq_order = Order(
                        userId=user,
                        variety='NORMAL',
                        tradingsymbol=pos['tradingsymbol'],
                        symboltoken=pos['symboltoken'],
                        transactiontype='SELL',
                        exchange=pos['exchange'],
                        ordertype='MARKET',
                        producttype='INTRADAY',
                        price=0.0,
                        marketPriceAtOrder=sell_price,
                        quantity=pos['netQty'],
                        filledShares=pos['netQty'],
                        unfilledShares=0,
                        averagePrice=sell_price,
                        orderstatus='complete',
                        angelOrderId='AUTO-SQ-' + str(int(time.time() * 1000)),
                        uniqueorderid='ASQ-UID-' + str(int(time.time() * 1000)),
                        message=f"Auto Square-Off at {sell_price} (3:15 PM auto-exit)",
                        tag='AUTO_SQUAREOFF'
                    )
                    sq_order.save()
                    
                    user.tradingBalance += revenue
                    total_revenue += revenue
                    
                    cron_logger.success(f"Auto squared off {pos['netQty']} of {pos['tradingsymbol']} at {sell_price}")
                except Exception as e:
                    cron_logger.error(f"Failed to square off {pos['tradingsymbol']}: {e}")

            user.save()
            cron_logger.success(f"User {user.id} balance updated: {user.tradingBalance}")
            
        cron_logger.success("✅ Auto Square-Off completed for all users.")
    except Exception as e:
        cron_logger.error(f"Critical error in Auto Square-Off: {e}")

def run_angel_login():
    try:
        from routes.angel import perform_angel_login
        from services.angel_one_rest_api import rest_api
        
        cron_logger.info('Starting scheduled Angel One login...')
        login_result = perform_angel_login()
        
        if login_result and login_result.get('status'):
            rest_api.initialize({
                'jwtToken': login_result['jwtToken'],
                'apiKey': login_result['apiKey'],
                'clientCode': login_result['clientCode'],
                'feedToken': login_result['feedToken']
            })
            cron_logger.success('Angel One Login & Service Update Complete')
        else:
            cron_logger.error("Angel One Login Failed.")
    except Exception as e:
        cron_logger.error(f"Critical Error in Angel Login Cron: {e}")

def start_scheduler():
    scheduler = BackgroundScheduler(timezone=timezone('Asia/Kolkata'))
    
    # 1. Angel Login Cron: Daily at 8:30 AM IST
    scheduler.add_job(run_angel_login, 'cron', hour=8, minute=30)
    
    # 2. Fetch Instruments Cron: Daily at 12:00 AM IST
    scheduler.add_job(fetch_instruments, 'cron', hour=0, minute=0)
    
    # 3. Pending Orders: Every 10 seconds (coalesce missed runs, max 1 instance)
    scheduler.add_job(
        check_and_execute_pending_orders, 
        'interval', 
        seconds=10,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=15
    )
    
    # 4. Auto Square-off Cron: Mon-Fri at 3:15 PM IST
    scheduler.add_job(run_auto_square_off, 'cron', hour=15, minute=15, day_of_week='mon-fri')
    
    # 5. Auto Index Scanner: Every 5 minutes during market hours (9:20 AM - 3:10 PM IST, Mon-Fri)
    # Starts at 9:20 (5 min after market open to let data stabilize)
    # Stops at 3:10 (5 min before square-off to avoid late entries)
    try:
        from cron.index_scanner import run_signal_scan_all_indices
        scheduler.add_job(
            run_signal_scan_all_indices,
            'interval',
            minutes=5,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=60,
            id='index_scanner'
        )
        cron_logger.info("Index scanner cron registered (every 5 min, market hours only)")
    except Exception as scanner_err:
        cron_logger.error(f"Failed to register index scanner cron: {scanner_err}")
    
    scheduler.start()
    cron_logger.success("Background scheduler started successfully.")
    
    # Run initial login check on startup asynchronously so it does not block Flask/Gunicorn startup
    import threading
    threading.Thread(target=run_angel_login, daemon=True).start()

