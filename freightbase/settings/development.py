from decouple import config
from .base import *  # noqa

DEBUG = True
CELERY_TASK_ALWAYS_EAGER = config("CELERY_TASK_ALWAYS_EAGER", default=True, cast=bool)
CORS_ALLOW_ALL_ORIGINS = True
