from mongoengine import Document, ReferenceField, StringField, FloatField, IntField, DateTimeField
import datetime

class Order(Document):
    userId = ReferenceField('User', required=True)
    variety = StringField(choices=['NORMAL', 'STOPLOSS', 'AMO', 'ROBO'], default='NORMAL', required=True)
    tradingsymbol = StringField(required=True)
    symboltoken = StringField(required=True)
    transactiontype = StringField(choices=['BUY', 'SELL'], required=True)
    exchange = StringField(choices=['NSE', 'BSE', 'NFO', 'MCX'], required=True)
    ordertype = StringField(choices=['MARKET', 'LIMIT', 'STOPLOSS_LIMIT', 'STOPLOSS_MARKET'], required=True)
    producttype = StringField(choices=['DELIVERY', 'INTRADAY', 'CARRYFORWARD', 'MARGIN'], required=True)
    
    price = FloatField(required=True)
    marketPriceAtOrder = FloatField(default=0.0)
    quantity = IntField(required=True)
    squareoff = FloatField(default=0.0)
    stoploss = FloatField(default=0.0)
    trailingstoploss = FloatField(default=0.0)
    triggerprice = FloatField(default=0.0)
    
    angelOrderId = StringField()
    message = StringField()
    tag = StringField()
    
    # Execution details
    averagePrice = FloatField(default=0.0)
    filledShares = IntField(default=0)
    unfilledShares = IntField()
    orderstatus = StringField(choices=['pending', 'open', 'complete', 'rejected', 'cancelled'], default='pending')
    uniqueorderid = StringField()
    updateTime = StringField()
    exchtime = StringField()
    exchorderupdatetime = StringField()
    
    createdAt = DateTimeField(default=datetime.datetime.utcnow)
    updatedAt = DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        'collection': 'orders',
        'indexes': ['userId', 'orderstatus'],
        'strict': False
    }

    def save(self, *args, **kwargs):
        if self.unfilledShares is None:
            self.unfilledShares = self.quantity
        self.updatedAt = datetime.datetime.utcnow()
        return super(Order, self).save(*args, **kwargs)
