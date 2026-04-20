"""
Pytest configuration: minimal Django setup using SQLite in-memory.
This lets tests run without Postgres/Redis/RabbitMQ.
"""
import os
import django
from django.conf import settings


def pytest_configure():
    if settings.configured:
        return

    settings.configure(
        DEBUG=False,
        SECRET_KEY='test-secret-not-for-production',
        DATABASES={
            'default': {
                'ENGINE': 'django.db.backends.sqlite3',
                'NAME': ':memory:',
            },
        },
        INSTALLED_APPS=[
            'django.contrib.auth',
            'django.contrib.contenttypes',
            'apps.masterdata',
            'apps.pricing',
            'apps.price_intelligence',
            'apps.orders',
        ],
        CACHES={
            'default': {
                'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            },
        },
        USE_TZ=True,
        TIME_ZONE='UTC',
        DEFAULT_AUTO_FIELD='django.db.models.BigAutoField',
        PRICING_CACHE_TTL=60,
        PRICING_DEFAULT_MARKUP=30,
    )
    django.setup()
