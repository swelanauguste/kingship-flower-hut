import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.environ.get('DJANGO_DEBUG', 'true').lower() == 'true'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'local-development-only-flower-hunt-change-in-production')
if not DEBUG and SECRET_KEY.startswith('local-development'):
    raise ValueError('Set DJANGO_SECRET_KEY before running in production.')
ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,[::1],testserver').split(',')
INSTALLED_APPS = ['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles', 'shop']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware', 'django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.common.CommonMiddleware', 'django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware', 'django.contrib.messages.middleware.MessageMiddleware', 'django.middleware.clickjacking.XFrameOptionsMiddleware', 'shop.analytics.InsightsMiddleware']
ROOT_URLCONF = 'config.urls'
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'DIRS': [BASE_DIR / 'templates'], 'APP_DIRS': True, 'OPTIONS': {'context_processors': ['django.template.context_processors.request', 'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages', 'shop.context_processors.store', 'shop.seo.seo_context']}}]
WSGI_APPLICATION = 'config.wsgi.application'
DATABASES = {'default': {
    'ENGINE': 'django.db.backends.sqlite3',
    'NAME': os.environ.get('SQLITE_PATH', BASE_DIR / 'db.sqlite3'),
    'OPTIONS': {'timeout': 30, 'transaction_mode': 'IMMEDIATE'},
}}
AUTH_PASSWORD_VALIDATORS = [{'NAME': f'django.contrib.auth.password_validation.{name}'} for name in ['UserAttributeSimilarityValidator', 'MinimumLengthValidator', 'CommonPasswordValidator', 'NumericPasswordValidator']]
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'America/St_Lucia'
USE_I18N = True
USE_TZ = True
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = Path(os.environ.get('MEDIA_ROOT', BASE_DIR / 'media'))
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
STORE_PHONE = os.environ.get('STORE_PHONE', '17582845648')
WHATSAPP_NUMBER = os.environ.get('WHATSAPP_NUMBER') or STORE_PHONE
SITE_URL = os.environ.get('SITE_URL', 'https://flower-hut.kingship.info').rstrip('/')
INSIGHTS_ENABLED = os.environ.get('INSIGHTS_ENABLED', 'true').lower() == 'true'
INSIGHTS_RETENTION_DAYS = 90
GEOIP_DATABASE_PATH = Path(os.environ.get('GEOIP_DATABASE_PATH', BASE_DIR / 'geoip' / 'City.mmdb'))
GEOIP_TRUSTED_PROXY_CIDRS = [value.strip() for value in os.environ.get('GEOIP_TRUSTED_PROXY_CIDRS', '').split(',') if value.strip()]
if not DEBUG:
    STORAGES = {
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.ManifestStaticFilesStorage'},
    }
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    CSRF_TRUSTED_ORIGINS = [value.strip() for value in os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS', 'https://flower-hut.kingship.info').split(',') if value.strip()]
    # Only the private gateway reaches Gunicorn. It preserves Pangolin's
    # X-Forwarded-Proto and the application is never published directly.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r'^healthz/$']
    SECURE_HSTS_SECONDS = 3600
    SECURE_REFERRER_POLICY = 'same-origin'
    DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
    SESSION_COOKIE_HTTPONLY = True
