import os
import requests
from utils.logger import create_logger

logger = create_logger('TelegramNotifier')

def send_telegram_message(html_message):
    """
    Sends an HTML-formatted message to the configured Telegram Chat/Group ID.
    Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from the environment.
    """
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    
    if not bot_token or not chat_id:
        logger.warn("Telegram BOT_TOKEN or CHAT_ID missing in environment variables. Skip sending message.")
        return False
        
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        'chat_id': chat_id,
        'text': html_message,
        'parse_mode': 'HTML',
        'disable_web_page_preview': True
    }
    
    try:
        response = requests.post(url, json=payload, timeout=15)
        res_json = response.json()
        if response.status_code == 200 and res_json.get('ok'):
            logger.success("Telegram notification sent successfully!")
            return True
        else:
            logger.error(f"Failed to send Telegram message. Status: {response.status_code}, Response: {res_json}")
            return False
    except Exception as e:
        logger.error(f"Error sending Telegram notification: {e}")
        return False
