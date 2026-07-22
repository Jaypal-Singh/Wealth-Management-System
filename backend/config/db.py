from mongoengine import connect
import os
import sys

def connect_db():
    try:
        mongo_uri = os.getenv("MONGO_URI")
        if not mongo_uri:
            print("❌ Error: MONGO_URI not found in environment variables")
            sys.exit(1)
        
        # Connect to MongoDB with optimized connection pooling & timeouts
        conn = connect(
            host=mongo_uri,
            connectTimeoutMS=5000,
            serverSelectionTimeoutMS=5000,
            socketTimeoutMS=10000,
            maxPoolSize=50,
            retryWrites=True
        )
        print(f"MongoDB Connected: {conn.nodes}")
    except Exception as error:
        print(f"Error connecting to Database: {error}")
        sys.exit(1)
