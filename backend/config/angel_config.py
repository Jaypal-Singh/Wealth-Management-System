from SmartApi import SmartConnect
import os
from dotenv import load_dotenv

load_dotenv()

def angel_setup():
    api_key = os.getenv("ANGEL_API_KEY")
    return SmartConnect(api_key=api_key)

smart_api = angel_setup()
