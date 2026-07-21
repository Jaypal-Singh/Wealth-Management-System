from mongoengine import Document, StringField, DateTimeField
import datetime

class Instrument(Document):
    token = StringField(required=True)
    symbol = StringField(required=True)
    name = StringField()
    expiry = StringField(default="")
    strike = StringField(default="")
    lotsize = StringField(default="")
    instrumenttype = StringField(default="")
    exch_seg = StringField(required=True)
    tick_size = StringField(default="")
    createdAt = DateTimeField(default=datetime.datetime.utcnow)
    updatedAt = DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        'collection': 'instruments',
        'indexes': [
            ['name', 'expiry', 'instrumenttype'],
            'symbol'
        ],
        'strict': False
    }

    def save(self, *args, **kwargs):
        self.updatedAt = datetime.datetime.utcnow()
        return super(Instrument, self).save(*args, **kwargs)
