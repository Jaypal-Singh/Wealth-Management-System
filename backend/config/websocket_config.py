WEBSOCKET_CONFIG = {
    # Reconnection settings
    'reconnection': {
        'enabled': True,
        'maxAttempts': 5,
        'delay': 1.0,        # 1 second
        'maxDelay': 5.0      # 5 seconds
    },

    # Heartbeat/Ping settings
    'heartbeat': {
        'interval': 30,    # 30 seconds
        'timeout': 10      # 10 seconds
    },

    # Subscription settings
    'subscription': {
        'maxTokensPerRequest': 50,  # Max tokens per subscription request
        'batchDelay': 0.1           # Delay between batch subscriptions (seconds)
    },

    # Connection timeout
    'connectionTimeout': 10      # 10 seconds
}
