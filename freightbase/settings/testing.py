from .base import *  # noqa
CELERY_TASK_ALWAYS_EAGER = True
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
import logging
logging.disable(logging.CRITICAL)
