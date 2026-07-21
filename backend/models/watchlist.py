from mongoengine import Document, ReferenceField, StringField, ListField, DateTimeField
import datetime

class Watchlist(Document):
    user = ReferenceField('User', required=True)
    name = StringField(required=True)
    stocks = ListField(ReferenceField('Instrument'))
    createdAt = DateTimeField(default=datetime.datetime.utcnow)
    updatedAt = DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        'collection': 'watchlists',
        'indexes': [
            {'fields': ['user', 'name'], 'unique': True}
        ],
        'strict': False
    }

    def save(self, *args, **kwargs):
        self.updatedAt = datetime.datetime.utcnow()
        return super(Watchlist, self).save(*args, **kwargs)
