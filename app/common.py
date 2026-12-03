from datetime import datetime, timezone
from uuid import uuid4

def uid():
    return uuid4().hex

def now():
    return datetime.now(timezone.utc)
