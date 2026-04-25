"""
Dev settings: SQLite + LocMemCache, no Postgres/Redis/Celery required.
"""
from .settings import *  # noqa: F401, F403

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db_dev.sqlite3',  # noqa: F405
    }
}

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    }
}

# Disable celery result backend that requires DB table
CELERY_RESULT_BACKEND = 'cache+memory://'
INSTALLED_APPS = [app for app in INSTALLED_APPS if app != 'django_celery_results']  # noqa: F405
