from mongoengine import connect
import os
import sys

def connect_db():
    try:
        mongo_uri = os.getenv("MONGO_URI")
        if not mongo_uri:
            print("❌ Error: MONGO_URI not found in environment variables")
            sys.exit(1)
        
        # Connect to MongoDB
        conn = connect(host=mongo_uri)
        print(f"MongoDB Connected: {conn.nodes}")
    except Exception as error:
        print(f"Error connecting to Database: {error}")
        sys.exit(1)
