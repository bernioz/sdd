"""
Configuración del proyecto SDD (Sistema de gestión documental).

Toda la configuración sensible o dependiente del entorno se lee desde variables
de entorno (o desde un archivo `.env` en la raíz de `backend/`). Ver `.env.example`.
"""

from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

# --------------------------------------------------------------------------- #
# Núcleo
# --------------------------------------------------------------------------- #
SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    # Django (sin django.contrib.admin: toda la gestión pasa por la API y sus
    # servicios, para que nada escape a las reglas de negocio ni a la auditoría).
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    # Terceros
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "django_otp",
    "django_otp.plugins.otp_email",
    # Apps del proyecto
    "apps.core",
    "apps.auditoria",
    "apps.usuarios",
    "apps.carpetas",
    "apps.documentos",
    "apps.flujos",
    "apps.firmas",
    "apps.notificaciones",
    "apps.redaccion",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
            ],
        },
    },
]

# --------------------------------------------------------------------------- #
# Base de datos (PostgreSQL obligatorio: la inmutabilidad se refuerza con triggers)
# --------------------------------------------------------------------------- #
DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://")}

# --------------------------------------------------------------------------- #
# Autenticación
# --------------------------------------------------------------------------- #
AUTH_USER_MODEL = "usuarios.Usuario"
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": env.int("PASSWORD_LARGO_MINIMO", default=10)},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sesiones: cookie HttpOnly, renovación por actividad, vida acotada.
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_NAME = "sdd_sesion"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = env.bool("COOKIES_SEGURAS", default=not DEBUG)
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = env.int("SESION_DURACION_SEGUNDOS", default=8 * 60 * 60)
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

CSRF_COOKIE_NAME = "sdd_csrftoken"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
CSRF_FAILURE_VIEW = "apps.core.views.fallo_csrf"

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Doble factor: código de 6 dígitos enviado al correo, obligatorio para todos los perfiles.
MFA_PREAUTH_SEGUNDOS = env.int("MFA_PREAUTH_SEGUNDOS", default=600)
MFA_MAX_INTENTOS = env.int("MFA_MAX_INTENTOS", default=5)
MFA_CODIGO_SEGUNDOS = env.int("MFA_CODIGO_SEGUNDOS", default=600)
# S-165: horas de validez del enlace de invitación para crear la cuenta.
INVITACION_HORAS = env.int("INVITACION_HORAS", default=72)
MFA_ESPERA_REENVIO_SEGUNDOS = env.int("MFA_ESPERA_REENVIO_SEGUNDOS", default=30)
# SOLO DESARROLLO: el código de 2FA que se envía es siempre este valor (p. ej. 111111).
# Se ignora por completo si DEBUG es False (ver apps/usuarios/autenticacion.py y supuesto S-125).
MFA_CODIGO_FIJO_DEV = env("MFA_CODIGO_FIJO_DEV", default="")

# --------------------------------------------------------------------------- #
# Reglas de negocio configurables
# --------------------------------------------------------------------------- #
# RN-10 (por confirmar): el autor no puede aprobar ni firmar su propio documento.
SEPARACION_FUNCIONES = env.bool("SEPARACION_FUNCIONES", default=True)

# Cantidad de proxies inversos de confianza delante de Django. Con 0 se usa
# REMOTE_ADDR y se ignora X-Forwarded-For (evita que un cliente falsee su IP).
NUM_PROXIES_CONFIABLES = env.int("NUM_PROXIES_CONFIABLES", default=0)

# --------------------------------------------------------------------------- #
# Internacionalización
# --------------------------------------------------------------------------- #
LANGUAGE_CODE = "es"
LANGUAGES = [("es", "Español")]
TIME_ZONE = env("TIME_ZONE", default="America/Santiago")
USE_I18N = True
USE_TZ = True

# --------------------------------------------------------------------------- #
# Archivos
# --------------------------------------------------------------------------- #
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Almacenamiento privado: NUNCA se sirve directamente; las descargas pasan por la API.
ALMACENAMIENTO_PRIVADO_DIR = Path(env("ALMACENAMIENTO_PRIVADO_DIR", default=str(BASE_DIR / "almacenamiento_privado")))

# Validación de archivos subidos (tipo real por contenido, no solo extensión).
DOCUMENTOS_TAMANO_MAXIMO_MB = env.int("DOCUMENTOS_TAMANO_MAXIMO_MB", default=50)
DOCUMENTOS_EXTENSIONES_PERMITIDAS = env.list(
    "DOCUMENTOS_EXTENSIONES_PERMITIDAS", default=["pdf", "docx", "xlsx", "pptx", "png", "jpg", "jpeg"]
)
# Punto de extensión para antivirus: clase con método `escanear(archivo) -> ResultadoEscaneo`.
ANTIVIRUS_BACKEND = env("ANTIVIRUS_BACKEND", default="apps.core.antivirus.SinAntivirus")
FILE_UPLOAD_PERMISSIONS = 0o640

# --------------------------------------------------------------------------- #
# Correo
# --------------------------------------------------------------------------- #
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
# Solo con el backend de archivos (desarrollo): cada correo queda como un archivo .log.
EMAIL_FILE_PATH = env("EMAIL_FILE_PATH", default=str(BASE_DIR / "correos_dev"))
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=25)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="SDD <no-responder@localhost>")

# Notificaciones (HU-34) y vencimientos (HU-35)
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:5173")
NOTIFICACIONES_CORREO_ACTIVO = env.bool("NOTIFICACIONES_CORREO_ACTIVO", default=True)
NOTIFICACIONES_CORREO_MAX_INTENTOS = env.int("NOTIFICACIONES_CORREO_MAX_INTENTOS", default=5)
DOCUMENTOS_DIAS_POR_VENCER = env.int("DOCUMENTOS_DIAS_POR_VENCER", default=30)

# Firma electrónica simple (FES)
FIRMA_CODIGO_VIGENCIA_MIN = env.int("FIRMA_CODIGO_VIGENCIA_MIN", default=10)
FIRMA_CODIGO_MAX_INTENTOS = env.int("FIRMA_CODIGO_MAX_INTENTOS", default=5)
FIRMA_CODIGO_REENVIO_SEG = env.int("FIRMA_CODIGO_REENVIO_SEG", default=60)
FIRMA_CODIGOS_POR_HORA = env.int("FIRMA_CODIGOS_POR_HORA", default=10)
FIRMA_CONFIRMACION_VIGENCIA_MIN = env.int("FIRMA_CONFIRMACION_VIGENCIA_MIN", default=5)

# Firma electrónica avanzada (FEA). Método por definir con el cliente (docs/fea.md):
# vacío = «Firmar con FEA» responde que aún no está disponible.
FIRMA_FEA_METODO = env("FIRMA_FEA_METODO", default="")
FIRMA_FEA_DIAS_AVISO_CERTIFICADO = env.int("FIRMA_FEA_DIAS_AVISO_CERTIFICADO", default=30)  # HU-32
# Portada de Administración (S-154): alerta en rojo desde estos días y documentos estancados.
FIRMA_FEA_DIAS_CRITICO_CERTIFICADO = env.int("FIRMA_FEA_DIAS_CRITICO_CERTIFICADO", default=7)
ADMIN_DIAS_DOCUMENTO_ESTANCADO = env.int("ADMIN_DIAS_DOCUMENTO_ESTANCADO", default=7)

# FirmaGob, FEA del Estado (S-161, apps/firmas/firmagob.py). Desactivado = FEA manual (S-152).
FIRMAGOB_ACTIVO = env.bool("FIRMAGOB_ACTIVO", default=False)
FIRMAGOB_URL = env("FIRMAGOB_URL", default="https://api.firma.cert.digital.gob.cl/firma/v2/files/tickets")
FIRMAGOB_API_TOKEN_KEY = env("FIRMAGOB_API_TOKEN_KEY", default="")
FIRMAGOB_SECRET = env("FIRMAGOB_SECRET", default="")
FIRMAGOB_ENTIDAD = env("FIRMAGOB_ENTIDAD", default="")  # nombre exacto de la institución en FirmaGob
FIRMAGOB_PROPOSITO = env("FIRMAGOB_PROPOSITO", default="Propósito General")  # o «Desatendido» (sin OTP)
# Solo ambiente de pruebas: RUN fijo del manual (11111111 atendida / 22222222 desatendida) en vez del RUT del firmante.
FIRMAGOB_RUN_PRUEBA = env("FIRMAGOB_RUN_PRUEBA", default="")
FIRMAGOB_TIMEOUT_SEG = env.int("FIRMAGOB_TIMEOUT_SEG", default=30)

# --------------------------------------------------------------------------- #
# Django REST Framework
# --------------------------------------------------------------------------- #
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.core.autenticacion.AutenticacionSesion"],
    "DEFAULT_PERMISSION_CLASSES": ["apps.core.permisos.AccesoCompleto"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.paginacion.Paginacion",
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.errores.manejador_excepciones",
    "DEFAULT_THROTTLE_RATES": {
        "autenticacion": env("LIMITE_AUTENTICACION", default="10/min"),
    },
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"]
    + (["rest_framework.renderers.BrowsableAPIRenderer"] if DEBUG else []),
    "SEARCH_PARAM": "buscar",
    "ORDERING_PARAM": "orden",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "SDD — API del sistema de gestión documental",
    "DESCRIPTION": (
        "API REST versionada. Autenticación por sesión (cookie HttpOnly + CSRF) "
        "con doble factor TOTP obligatorio para firmantes. Los errores siguen el "
        "formato `{codigo, mensaje, detalles}`."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "NivelAccesoEnum": "apps.carpetas.models.NivelAcceso",
        "RolEnum": "apps.usuarios.models.Rol",
        "EstadoDocumentoEnum": "apps.documentos.constantes.Estado",
        "EstadoLoginEnum": ["autenticado", "requiere_2fa"],
        "TipoFirmaEnum": "apps.flujos.models.TipoFirma",
        "VisibilidadEnum": "apps.documentos.constantes.Visibilidad",
    },
    "SERVE_PERMISSIONS": (
        ["rest_framework.permissions.AllowAny"] if DEBUG else ["apps.core.permisos.EsAdministrador"]
    ),
}

# --------------------------------------------------------------------------- #
# Celery
# --------------------------------------------------------------------------- #
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default=CELERY_BROKER_URL)
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_BEAT_SCHEDULE = {
    "verificar-cadena-auditoria": {
        "task": "apps.auditoria.tasks.verificar_cadena_auditoria",
        "schedule": crontab(hour=3, minute=0),
    },
    "procesar-vencimientos": {  # HU-35, RN-13
        "task": "apps.documentos.tasks.procesar_vencimientos_diarios",
        "schedule": crontab(hour=0, minute=15),
    },
    "avisar-certificado-fea": {  # HU-32
        "task": "apps.firmas.tasks.avisar_certificado_fea",
        "schedule": crontab(hour=8, minute=0),
    },
    "reenviar-correos-pendientes": {  # HU-34
        "task": "apps.notificaciones.tasks.reenviar_correos_pendientes",
        "schedule": crontab(minute="*/10"),
    },
}

# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"consola": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["consola"], "level": env("LOG_LEVEL", default="INFO")},
}

# Espera creciente entre intentos fallidos del código de 2FA (django-otp).
OTP_EMAIL_THROTTLE_FACTOR = 1
