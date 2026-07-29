from mongoengine import Document, ReferenceField, StringField, FloatField, IntField, DictField, DateTimeField
import datetime

class TradeHistory(Document):
    userId = ReferenceField('User', required=True)
    orderId = StringField()  # Links to the opening Order ID
    symbol = StringField(required=True)
    signal_type = StringField(required=True)  # 'bullish' or 'bearish'
    transaction_type = StringField(required=True)  # 'BUY' or 'SELL'
    entry_price = FloatField(required=True)
    current_price = FloatField(default=0.0)
    highest_price = FloatField(default=0.0)
    lowest_price = FloatField(default=0.0)
    quantity = IntField(default=1)
    
    trade_plan = DictField()  # Stores the TPs (TP1 to TP5) and initial stop loss
    current_phase = IntField(default=0)
    current_sl = FloatField()
    initial_sl = FloatField()
    
    status = StringField(choices=['active', 'complete', 'cancelled'], default='active')
    pnl = FloatField(default=0.0)
    pnl_pct = FloatField(default=0.0)
    
    exit_price = FloatField()
    exit_reason = StringField()
    timeframe = StringField(default='FIVE_MINUTE')
    
    createdAt = DateTimeField(default=datetime.datetime.utcnow)
    updatedAt = DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        'collection': 'history',  # collection name 'history' as requested
        'indexes': ['userId', 'status', 'symbol'],
        'strict': False
    }

    def save(self, *args, **kwargs):
        self.updatedAt = datetime.datetime.utcnow()
        return super(TradeHistory, self).save(*args, **kwargs)
