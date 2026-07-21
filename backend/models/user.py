import bcrypt
from mongoengine import Document, StringField, FloatField, DateTimeField
import datetime

class User(Document):
    name = StringField(required=True)
    email = StringField(required=True, unique=True)
    password = StringField(required=True)
    profilePic = StringField(default=None, null=True)
    tradingBalance = FloatField(default=0.0)
    createdAt = DateTimeField(default=datetime.datetime.utcnow)
    updatedAt = DateTimeField(default=datetime.datetime.utcnow)
    
    meta = {
        'collection': 'users',
        'indexes': ['email'],
        'strict': False
    }

    def save(self, *args, **kwargs):
        if not self.pk or 'password' in self._get_changed_fields():
            # Ensure we encode string password
            password_bytes = self.password.encode('utf-8')
            salt = bcrypt.gensalt(10)
            hashed = bcrypt.hashpw(password_bytes, salt)
            self.password = hashed.decode('utf-8')
        
        self.updatedAt = datetime.datetime.utcnow()
        return super(User, self).save(*args, **kwargs)

    def match_password(self, entered_password):
        try:
            return bcrypt.checkpw(
                entered_password.encode('utf-8'), 
                self.password.encode('utf-8')
            )
        except Exception:
            return False
