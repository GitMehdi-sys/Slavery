"""
Django base settings for SLAVERY Gamified Karma CCTV Central Server.
Compatible with Django 5.x / 6.x, DRF, SimpleJWT, Channels, and Celery.
"""

from datetime import timedelta
from importlib.util import find_spec
from pathlib import Path
import os
from dotenv import load_dotenv

# Build paths inside the project: BASE_DIR is backend/
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR.parent / '.env', override=False)

SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    os.environ.get('SECRET_KEY', 'django-insecure-cctv-distributed-har-monitoring-system-key-2026')
)

DEBUG = os.environ.get('DEBUG', 'True').lower() in ('1', 'true', 'yes')

ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', '*').split(',')

# Custom User Model
AUTH_USER_MODEL = 'users.UserProfile'

# Application definition
DJANGO_APPS = [
    'daphne',  # ASGI server for Channels
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

THIRD_PARTY_APPS = [
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'channels',
    'drf_spectacular',
    'django_filters',
]

if find_spec('django_celery_beat') is not None:
    THIRD_PARTY_APPS.append('django_celery_beat')

LOCAL_APPS = [
    'apps.core',
    'apps.nodes',
    'apps.streams',
    'apps.detections',
    'apps.alerts',
    'apps.users',
    'apps.identity',
    'apps.karma',
    'apps.gamification',
    'apps.policies',
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

# Database: SQLite for local dev, PostgreSQL when DB_HOST / DATABASE_URL is configured
if os.environ.get('DB_HOST') and os.environ.get('DB_NAME'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('DB_NAME', 'slavery_db'),
            'USER': os.environ.get('DB_USER', 'postgres'),
            'PASSWORD': os.environ.get('DB_PASSWORD', 'password'),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Static files
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

# Media files (Recordings, local fallback snapshots)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
UPLOAD_DETECTOR_MODEL = Path(os.getenv('UPLOAD_DETECTOR_MODEL', BASE_DIR.parent / 'src/models/yolo11n.pt'))
DETECTOR_FILE_BYTES = 32 * 1024 * 1024
# Allow multipart headers and fields separately from the file limit.
DETECTOR_REQUEST_BYTES = DETECTOR_FILE_BYTES + 2 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = DETECTOR_REQUEST_BYTES

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ── Django REST Framework & SimpleJWT ─────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=14),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
}

# ── OpenAPI / Swagger (drf-spectacular) ───────────────────────────────────────
SPECTACULAR_SETTINGS = {
    'TITLE': 'SLAVERY — Gamified Karma CCTV Surveillance API',
    'DESCRIPTION': (
        'Central Server API for real-time CCTV Human Activity Recognition, '
        'identity resolution, gamified karma scoring, public leaderboards, and SuperAdmin cockpit.'
    ),
    'VERSION': '3.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
}

# ── CORS Settings (React Web & Flutter Mobile) ────────────────────────────────
CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = [
    'http://localhost:3000',
    'http://127.0.0.1:3000',
    'http://localhost:4200',
    'http://127.0.0.1:4200',
    'http://localhost:5173',
    'http://127.0.0.1:5173',
    'http://localhost:8000',
    'http://127.0.0.1:8000',
]
CORS_ALLOW_METHODS = ['DELETE', 'GET', 'OPTIONS', 'PATCH', 'POST', 'PUT']
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    'x-node-signature',
    'x-2fa-token',
]

# ── Django Channels ───────────────────────────────────────────────────────────
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels.layers.InMemoryChannelLayer',
    },
}

# ── Celery Configuration ──────────────────────────────────────────────────────
REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TASK_ALWAYS_EAGER = os.environ.get('CELERY_TASK_ALWAYS_EAGER', 'False').lower() in ('1', 'true')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'UTC'

try:
    from celery.schedules import crontab
    CELERY_BEAT_SCHEDULE = {
        'rerank-leaderboard': {
            'task': 'tasks.celery_tasks.rerank_leaderboard',
            'schedule': 30.0,
        },
        'purge-expired-anonymous': {
            'task': 'tasks.celery_tasks.purge_expired_anonymous',
            'schedule': crontab(hour=2, minute=0),
        },
        'daily-report': {
            'task': 'tasks.celery_tasks.generate_daily_report',
            'schedule': crontab(hour=0, minute=0),
        },
        'update-streaks': {
            'task': 'tasks.celery_tasks.update_streaks',
            'schedule': crontab(hour=0, minute=5),
        },
    }
except ImportError:
    CELERY_BEAT_SCHEDULE = {}

# ── S3 / MinIO Snapshot Storage ───────────────────────────────────────────────
USE_S3_STORAGE = os.environ.get('USE_S3_STORAGE', 'False').lower() in ('1', 'true')
AWS_ACCESS_KEY_ID = os.environ.get('S3_ACCESS_KEY', '')
AWS_SECRET_ACCESS_KEY = os.environ.get('S3_SECRET_KEY', '')
AWS_STORAGE_BUCKET_NAME = os.environ.get('S3_BUCKET', 'slavery-snapshots')
AWS_S3_ENDPOINT_URL = os.environ.get('S3_ENDPOINT') or None
AWS_DEFAULT_ACL = 'private'
AWS_QUERYSTRING_EXPIRE = 300  # 5-minute signed URL TTL

if USE_S3_STORAGE and find_spec('storages') is not None:
    DEFAULT_FILE_STORAGE = 'storages.backends.s3boto3.S3Boto3Storage'

# ── Firebase Cloud Messaging ──────────────────────────────────────────────────
FIREBASE_CREDENTIALS_PATH = os.environ.get('FIREBASE_CREDENTIALS_PATH', 'firebase-creds.json')

# ── Edge Node Security & Karma Tunables ───────────────────────────────────────
NODE_HMAC_SECRET = os.environ.get('NODE_HMAC_SECRET', 'slavery-dev-node-hmac-secret')

KARMA_CONFIG = {
    'ANONYMOUS_TTL_DAYS': 60,
    'MAX_KARMA_DELTA_PER_DAY': 100,
    'CLAIM_SIMILARITY_THRESHOLD': 0.75,
    'CLAIM_MANUAL_REVIEW_MIN': 0.55,
    'USER_MATCH_THRESHOLD': 0.70,
    'ANON_MATCH_THRESHOLD': 0.60,
}

# ── CCTV Surveillance System Configuration ────────────────────────────────────
CCTV_CONFIG = {
    'HEARTBEAT_TIMEOUT': 10.0,
    'CPU_HIGH_THRESHOLD': 80.0,
    'RAM_HIGH_THRESHOLD': 88.0,
    'FPS_DROP_THRESHOLD': 0.5,
    'NO_FRAME_TIMEOUT': 8.0,
    'COOLDOWN_NODE_CPU': 30.0,
    'COOLDOWN_NODE_RAM': 30.0,
    'COOLDOWN_STREAM': 15.0,
    'COOLDOWN_FPS': 20.0,
    'SUMMARY_INTERVAL': 60.0,
    'RECORDING_ENABLED': False,
    'RECORDING_DIR': BASE_DIR / 'recordings',
}
