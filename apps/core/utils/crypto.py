import hashlib
import secrets

from django.core import signing


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def sign_payload(value: str, salt: str) -> str:
    return signing.TimestampSigner(salt=salt).sign(value)


def unsign_payload(token: str, salt: str, max_age: int) -> str:
    return signing.TimestampSigner(salt=salt).unsign(token, max_age=max_age)
