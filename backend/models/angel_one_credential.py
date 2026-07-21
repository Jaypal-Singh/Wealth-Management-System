from mongoengine import Document, StringField, DateTimeField
import datetime

class AngelOneCredential(Document):
    angel_client_id = StringField(required=True)
    angel_api_key = StringField(required=True)
    angel_password = StringField(required=True)
    angel_totp_key = StringField(required=True)
    
    feedToken = StringField()
    jwtToken = StringField()
    refreshToken = StringField()
    token_expiry = DateTimeField()
    
    createdAt = DateTimeField(default=datetime.datetime.utcnow)
    updatedAt = DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        'collection': 'angelonecredentials',
        'strict': False
    }

    def save(self, *args, **kwargs):
        self.updatedAt = datetime.datetime.utcnow()
        return super(AngelOneCredential, self).save(*args, **kwargs)
