"""Settings used by the test suite.

Tests must never touch a production database. `.env` points at Supabase once the
app is deployed, and pytest-django would happily CREATE DATABASE there — so the
database configuration is pinned to a local Postgres here, independent of what
`.env` says.

Override the host/port with TEST_POSTGRES_* if your local Postgres is elsewhere.
"""

import os

from config.settings import *  # noqa: F401,F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("TEST_POSTGRES_DB", "thesisledger"),
        "USER": os.environ.get("TEST_POSTGRES_USER", "thesisledger"),
        "PASSWORD": os.environ.get("TEST_POSTGRES_PASSWORD", "thesisledger"),
        "HOST": os.environ.get("TEST_POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("TEST_POSTGRES_PORT", "5434"),
        "OPTIONS": {"sslmode": "prefer"},
    }
}

# Nothing in the suite should reach a broker or an LLM; conftest stubs both.
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
CELERY_BROKER_USE_SSL = None
CELERY_REDIS_BACKEND_USE_SSL = None
REDIS_URL = "redis://localhost:6379/0"
USE_REAL_ANALYSIS = False
