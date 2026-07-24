import os
import csv
import datetime

# CSV file path: saved in the backend root directory as trades_history.csv
CSV_FILE_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'trades_history.csv'))

def log_trade_to_csv(trade):
    """
    Appends a closed trade record to the trades_history.csv file.
    All stock details, entry, exit, timeframe, profit/loss, tp, sl, etc.
    """
    try:
        # Extract trade plan details if available
        trade_plan = trade.get('trade_plan', {})
        stop_loss_plan = trade_plan.get('stop_loss', {})
        targets = trade_plan.get('targets', [])
        
        # Target prices (TP1 to TP5)
        tp1 = targets[0].get('price') if len(targets) > 0 else None
        tp2 = targets[1].get('price') if len(targets) > 1 else None
        tp3 = targets[2].get('price') if len(targets) > 2 else None
        tp4 = targets[3].get('price') if len(targets) > 3 else None
        tp5 = targets[4].get('price') if len(targets) > 4 else None
        
        # Timeframe
        # If we have market_context in trade_plan, timeframe might be there, or in the signal result
        timeframe = trade_plan.get('market_context', {}).get('timeframe') or trade.get('timeframe') or 'Dual (1m/5m)'
        
        row = {
            'Trade ID': trade.get('trade_id'),
            'User ID': trade.get('user_id'),
            'Symbol': trade.get('symbol'),
            'Signal Type': trade.get('signal_type'),
            'Timeframe': timeframe,
            'Entry Price': trade.get('entry_price'),
            'Exit Price': trade.get('exit_price'),
            'Quantity': trade.get('quantity'),
            'Profit/Loss (INR)': trade.get('pnl'),
            'Profit/Loss (%)': trade.get('pnl_pct'),
            'Initial Stop Loss': trade.get('initial_sl') or stop_loss_plan.get('initial'),
            'Final Stop Loss': trade.get('current_sl') or stop_loss_plan.get('current'),
            'TP1': tp1,
            'TP2': tp2,
            'TP3': tp3,
            'TP4': tp4,
            'TP5': tp5,
            'Exit Reason': trade.get('exit_reason'),
            'Created At': trade.get('created_at'),
            'Closed At': trade.get('closed_at')
        }
        
        file_exists = os.path.exists(CSV_FILE_PATH)
        fieldnames = list(row.keys())
        
        with open(CSV_FILE_PATH, 'a', newline='', encoding='utf-8') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            if not file_exists:
                writer.writeheader()
            writer.writerow(row)
            
        print(f"✅ Logged trade {trade.get('trade_id')} to CSV at {CSV_FILE_PATH}")
    except Exception as e:
        print(f"❌ Error logging trade to CSV: {e}")
