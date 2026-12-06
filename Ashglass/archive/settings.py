import os
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE_DIR = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DATA_DIR", BASE_DIR.parent / ".data"))
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
keyfile = DATA / "session.key"
if not keyfile.exists():
    with NamedTemporaryFile(mode="w", dir=DATA) as temp:
        temp.write(secrets.token_urlsafe(64))
        temp.flush()
        try:
            os.link(temp.name, keyfile)
        except FileExistsError:
            pass
SECRET_KEY = keyfile.read_text()
if not os.environ.get("FLAG"):
    raise RuntimeError("Set the FLAG environment variable before starting the archive.")

DEBUG = False
ALLOWED_HOSTS = [s.strip() for s in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",") if s.strip()]
CSRF_TRUSTED_ORIGINS = [
    origin.strip() for origin in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
ROOT_URLCONF = "archive.urls"
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "archive"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "archive.security.Headers",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": DATA / "archive.sqlite3",
                         "OPTIONS": {"timeout": 12, "transaction_mode": "IMMEDIATE"}}}
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
              "OPTIONS": {"context_processors": ["django.template.context_processors.request",
                                                  "django.contrib.auth.context_processors.auth"]}}]
USE_TZ = True
LANGUAGE_CODE = "ru"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/login/"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = os.getenv("HTTPS_COOKIES") == "1"
SESSION_COOKIE_NAME = "folio_session"
CSRF_COOKIE_NAME = "folio_csrf"
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 86400
DATA_UPLOAD_MAX_MEMORY_SIZE = 16384
DATA_UPLOAD_MAX_NUMBER_FIELDS = 8
DATA_UPLOAD_MAX_NUMBER_FILES = 0
