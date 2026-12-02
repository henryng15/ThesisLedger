"""Django settings for ThesisLedger."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

# override=True so editing .env actually takes effect locally. Without it a
# stale exported variable silently wins and you debug the wrong database.
# On Railway there is no .env file, so the platform's environment still rules.
load_dotenv(REPO_ROOT / ".env", override=True)


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def env_bool(key: str, default: bool = False) -> bool:
    return env(key, str(default)).lower() in {"1", "true", "yes", "on"}


def env_list(key: str, default: str = "") -> list[str]:
    return [item.strip() for item in env(key, default).split(",") if item.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-insecure-change-me")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,0.0.0.0")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "drf_spectacular",
    "apps.core",
    "apps.ledger",
    "apps.ingestion",
    "apps.rag",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "thesisledger"),
        "USER": env("POSTGRES_USER", "thesisledger"),
        "PASSWORD": env("POSTGRES_PASSWORD", "thesisledger"),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": int(env("POSTGRES_CONN_MAX_AGE", "60")),
        "OPTIONS": {"sslmode": env("POSTGRES_SSLMODE", "prefer")},
    }
}

# Supabase's pooled endpoint runs pgbouncer in transaction mode, which cannot
# keep a server-side cursor open between statements. Harmless on a direct
# connection, required on the pooler.
DISABLE_SERVER_SIDE_CURSORS = env_bool("DISABLE_SERVER_SIDE_CURSORS", False)

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "ThesisLedger API",
    "DESCRIPTION": "Turns an investment thesis into claims checked against SEC filings.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
# The frontend (Vercel) is a different origin from the API (Railway), so
# unsafe-method requests need that origin trusted for CSRF too.
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "http://localhost:3000")

# Railway terminates TLS at its edge and forwards the request over HTTP.
if env_bool("TRUST_PROXY_SSL_HEADER", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Redis (broker + cache)
REDIS_URL = env("REDIS_URL", "redis://localhost:6379/0")

# Celery configuration
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 600  # 10 minutes max per task

# Fail fast when the broker is down. The API falls back to running analysis
# inline, so a request must not block on twenty reconnect attempts first.
# A rediss:// URL alone leaves kombu with "no ssl options, defaulting to
# insecure SSL behaviour" — encrypted but unverified, so a MITM still works.
# Managed Redis (Upstash) uses public CAs, so require verification.
if REDIS_URL.startswith("rediss://"):
    import ssl as _ssl

    CELERY_BROKER_USE_SSL = {"ssl_cert_reqs": _ssl.CERT_REQUIRED}
    CELERY_REDIS_BACKEND_USE_SSL = {"ssl_cert_reqs": _ssl.CERT_REQUIRED}

CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = False
CELERY_BROKER_CONNECTION_MAX_RETRIES = 0
CELERY_BROKER_TRANSPORT_OPTIONS = {
    "max_retries": 0,
    # An idle worker re-issues BRPOP on every timeout, and Upstash bills per
    # command. A longer block means far fewer commands for the same latency
    # ceiling: a job still starts within this many seconds of being queued.
    "socket_timeout": 30,
    "polling_interval": float(env("CELERY_POLLING_INTERVAL", "5")),
}
CELERY_REDIS_RETRY_ON_TIMEOUT = False
CELERY_RESULT_BACKEND_MAX_RETRIES = 0

# Ollama configuration. OLLAMA_URL is the single source of truth for the
# endpoint; OLLAMA_BASE_URL is kept as an alias for older callers.
OLLAMA_URL = env("OLLAMA_URL", env("OLLAMA_BASE_URL", "http://localhost:11434"))
OLLAMA_BASE_URL = OLLAMA_URL

# Ollama runs on a separate host and is reachable over the public internet, so
# the gateway in front of it requires a bearer token. Empty means no auth,
# which is only safe when Ollama is on localhost.
OLLAMA_TOKEN = env("OLLAMA_TOKEN", "")
OLLAMA_MODEL = env("OLLAMA_MODEL", "llama3.2:3b")
OLLAMA_TEMPERATURE = float(env("OLLAMA_TEMPERATURE", "0"))
OLLAMA_SEED = int(env("OLLAMA_SEED", "0"))
OLLAMA_EMBED_MODEL = env("OLLAMA_EMBED_MODEL", "nomic-embed-text")
LLM_PROVIDER = env("LLM_PROVIDER", "ollama")

# How long to wait on Ollama before falling back to Anthropic. CPU inference
# is measured in minutes, so this is a "is it going to answer soon" check, not
# a generous ceiling.
LLM_TIMEOUT_SECONDS = float(env("LLM_TIMEOUT_SECONDS", "30"))

# Fallback provider. Empty key disables the fallback: Ollama timing out then
# surfaces as an error instead of silently costing money.
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL", "claude-opus-5")

# Analysis mode: set to True to use real LangGraph pipeline
USE_REAL_ANALYSIS = env_bool("USE_REAL_ANALYSIS", False)

# Retrieval strategy: hybrid_rrf (dense + lexical, fused by reciprocal rank over
# a RETRIEVAL_POOL-deep list), dense (pgvector only) or lexical (Postgres
# full-text only). hybrid_rrf is the default on measurement: it loses to lexical
# on success@5 and beats it end-to-end by 0.058 macro-F1, because it surfaces
# passages the verifier will commit on. See eval/README.md.
RETRIEVAL_STRATEGY = env("RETRIEVAL_STRATEGY", "hybrid_rrf")
RETRIEVAL_POOL = int(env("RETRIEVAL_POOL", "30"))
# Passages handed to the verifier. It scores each one and picks the strongest,
# so this doubles as the rerank depth: raising it trades latency for the
# chance that the evidence was ranked below position k.
RETRIEVAL_K = int(env("RETRIEVAL_K", "5"))

# Claim extraction runs on Anthropic, not the local model: it is a short,
# user-facing step, and llama3.2:3b needs minutes per thesis on CPU. Haiku is
# the default for cost; override to compare. The key comes from the
# environment and is never committed.
CLAIM_EXTRACTION_MODEL = env("CLAIM_EXTRACTION_MODEL", "claude-haiku-5-5")
CLAIM_EXTRACTION_TIMEOUT_SECONDS = float(env("CLAIM_EXTRACTION_TIMEOUT_SECONDS", "60"))

# Verdict backend: "nli" (fine-tuned cross-encoder in ONNX, see
# apps/rag/verifier.py and ml/verifier/) or "llm" (prompted Ollama model).
# nli is the default on measurement: macro-F1 0.717 against the LLM's 0.227 on
# the same 100 test claims, and 3.8 s per claim against 171 s. See
# eval/README.md. It needs the model in VERIFIER_MODEL_DIR; with no model the
# verdict path fails rather than falling back, because a silent downgrade to
# the LLM would make a run's numbers unexplainable.
VERIFIER_BACKEND = env("VERIFIER_BACKEND", "nli")
VERIFIER_MODEL_DIR = env("VERIFIER_MODEL_DIR", str(REPO_ROOT / "ml" / "artifacts" / "verifier" / "finetuned"))
# fp32, deliberately: int8 dynamic quantization collapses DeBERTa-v3 to
# near-single-class output (measured in ml/artifacts/verifier/metrics.json),
# a known consequence of its disentangled attention.
VERIFIER_ONNX_FILE = env("VERIFIER_ONNX_FILE", "model.onnx")
VERIFIER_MAX_LEN = int(env("VERIFIER_MAX_LEN", "512"))
# 0 lets onnxruntime choose (one thread per core). Measured on a 16-core box,
# 4 threads beat that: 383 vs 498 ms per pair, the rest lost to contention.
VERIFIER_THREADS = int(env("VERIFIER_THREADS", "4"))
# Temperature for the confidence shown with a verdict, not for the verdict
# itself. Fitted by NLL on held-out 10-K pairs: ECE 0.070 -> 0.040 on companies
# it was not fitted on. Verdict-level confidence stays optimistic on a new
# company (eval/analysis/calibration.md); 1.0 restores the raw softmax.
VERIFIER_DISPLAY_TEMPERATURE = float(env("VERIFIER_DISPLAY_TEMPERATURE", "2.16"))
VERIFIER_ENTAIL_THRESHOLD = float(env("VERIFIER_ENTAIL_THRESHOLD", "0.5"))
VERIFIER_CONTRADICT_THRESHOLD = float(env("VERIFIER_CONTRADICT_THRESHOLD", "0.5"))

# Part of the analysis cache key. Bump it whenever the model, prompt or
# retrieval changes, so verdicts produced by the old pipeline are not served.
PIPELINE_VERSION = env("PIPELINE_VERSION", "5")

# nomic-embed-text is trained with the task prefixes "search_document: " on
# indexed text and "search_query: " on queries, and does not add them itself.
# They default to empty because a prefix on the query side alone would not match
# vectors already in the index: changing these means re-embedding the corpus.
# eval/configs/prefix.yaml measures the pair against a re-embedded corpus.
EMBED_DOCUMENT_PREFIX = env("EMBED_DOCUMENT_PREFIX", "")
EMBED_QUERY_PREFIX = env("EMBED_QUERY_PREFIX", "")
EMBED_BATCH_SIZE = int(env("EMBED_BATCH_SIZE", "32"))

# Embedding dimension for pgvector columns (Ollama nomic-embed-text = 768).
EMBEDDING_DIM = int(env("EMBEDDING_DIM", "768"))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "{levelname} {name} {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
