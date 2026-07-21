from mongoengine import Document, StringField, ListField, IntField, DateTimeField
import datetime

class OptionChainCache(Document):
    name = StringField(required=True)
    expirydate = StringField(required=True)
    data = ListField(required=True)
    count = IntField(default=0)
    updatedAt = DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        'collection': 'optionchaincaches',
        'indexes': [
            {'fields': ['name', 'expirydate'], 'unique': True},
            {'fields': ['updatedAt'], 'expireAfterSeconds': 7 * 24 * 60 * 60}
        ],
        'strict': False
    }
