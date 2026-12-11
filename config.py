# ============================================================
# KEYSEC Nexus Intelligence — Central Configuration
# File: config.py
# ============================================================
# All environment-specific settings live here.
# To switch LLM models or providers, only this file changes.
# Uses python-dotenv: create a .env file to override defaults.
# ============================================================

import os
from pathlib import Path
from dotenv import load_dotenv
from pathlib import Path

# Explicitly find .env relative to this file so it loads regardless of cwd
_env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=_env_path, override=True)

BASE_DIR = Path(__file__).resolve().parent


# ============================================================
# LLM PROVIDER REGISTRY
# ============================================================
# Add new providers here. Each needs a base_url and client_type.
# client_type: "ollama" | "openai_compatible"
# ============================================================

LLM_PROVIDERS = {
    "ollama": {
        "base_url": os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        "api_key": None,
        "client_type": "ollama",
        "description": "Ollama local LLM server",
    },
    "lmstudio": {
        "base_url": os.getenv("LMSTUDIO_BASE_URL", "http://localhost:1234/v1"),
        "api_key": "lm-studio",
        "client_type": "openai_compatible",
        "description": "LM Studio local server (OpenAI-compatible API)",
    },
    "vllm": {
        "base_url": os.getenv("VLLM_BASE_URL", "http://localhost:8000/v1"),
        "api_key": os.getenv("VLLM_API_KEY", "token-keysec"),
        "client_type": "openai_compatible",
        "description": "vLLM high-performance local inference server",
    },
    "custom": {
        "base_url": os.getenv("CUSTOM_LLM_BASE_URL", "http://localhost:8080/v1"),
        "api_key": os.getenv("CUSTOM_LLM_API_KEY", None),
        "client_type": "openai_compatible",
        "description": "Custom OpenAI-compatible local endpoint",
    },
}


# ============================================================
# MODEL REGISTRY
# ============================================================
# Friendly model profiles. Set ACTIVE_MODEL_PROFILE in .env
# to switch models without touching any other file.
# ============================================================

MODEL_PROFILES = {
    # --- Ollama Models ---
    "llama3.2": {
        "provider": "ollama",
        "model": "llama3.2",
        "context_window": 128000,
        "supports_json_mode": False,
        "recommended_for": ["narrative", "analysis", "general"],
        "description": "Meta Llama 3.2 — current default",
    },
    "llama3.1-8b": {
        "provider": "ollama",
        "model": "llama3.1:8b",
        "context_window": 128000,
        "supports_json_mode": True,
        "recommended_for": ["narrative", "analysis", "structured_output"],
        "description": "Meta Llama 3.1 8B — better structured JSON output",
    },
    "llama3.1-70b": {
        "provider": "ollama",
        "model": "llama3.1:70b",
        "context_window": 128000,
        "supports_json_mode": True,
        "recommended_for": ["complex_analysis", "narrative", "slang_detection"],
        "description": "Meta Llama 3.1 70B — highest capability, needs GPU",
    },
    "qwen2.5-7b": {
        "provider": "ollama",
        "model": "qwen2.5:7b",
        "context_window": 32000,
        "supports_json_mode": True,
        "recommended_for": ["slang_detection", "structured_output", "classification"],
        "description": "Qwen 2.5 7B — excellent JSON/structured output",
    },
    "qwen2.5-14b": {
        "provider": "ollama",
        "model": "qwen2.5:14b",
        "context_window": 32000,
        "supports_json_mode": True,
        "recommended_for": ["slang_detection", "structured_output", "complex_analysis"],
        "description": "Qwen 2.5 14B — best balance of speed + structured reasoning",
    },
    "mistral-7b": {
        "provider": "ollama",
        "model": "mistral:7b",
        "context_window": 32000,
        "supports_json_mode": True,
        "recommended_for": ["narrative", "classification"],
        "description": "Mistral 7B — fast, efficient general purpose",
    },
    "phi3-mini": {
        "provider": "ollama",
        "model": "phi3:mini",
        "context_window": 128000,
        "supports_json_mode": False,
        "recommended_for": ["low_resource", "classification"],
        "description": "Microsoft Phi-3 Mini — runs on CPU-only servers",
    },
    "lmstudio-default": {
        "provider": "lmstudio",
        "model": "local-model",
        "context_window": 4096,
        "supports_json_mode": False,
        "recommended_for": ["general"],
        "description": "Whatever model is loaded in LM Studio",
    },
}


# ============================================================
# ACTIVE CONFIGURATION — resolved from .env or defaults
# ============================================================

ACTIVE_MODEL_PROFILE = os.getenv("ACTIVE_MODEL_PROFILE", "llama3.2")

_active   = MODEL_PROFILES.get(ACTIVE_MODEL_PROFILE, MODEL_PROFILES["llama3.2"])
_provider = LLM_PROVIDERS.get(_active["provider"], LLM_PROVIDERS["ollama"])

LLM_PROVIDER_NAME  = _active["provider"]
LLM_MODEL_NAME     = _active["model"]
LLM_BASE_URL       = _provider["base_url"]
LLM_API_KEY        = _provider["api_key"]
LLM_CLIENT_TYPE    = _provider["client_type"]
LLM_CONTEXT_WINDOW = _active["context_window"]
LLM_JSON_MODE      = _active["supports_json_mode"]
LLM_PROFILE_META   = _active


# ============================================================
# FLASK CONFIG CLASSES
# ============================================================

class Config:
    """Base configuration — shared across all environments."""

    # --- Security ---
    SECRET_KEY              = os.getenv("SECRET_KEY") or None  # app.py generates + persists one if unset
    WTF_CSRF_ENABLED        = True
    WTF_CSRF_TIME_LIMIT     = 3600
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE   = False  # True when HTTPS is enabled

    # --- Database ---
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{BASE_DIR / 'keysec_nexus.db'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 3600,
    }

    # --- LLM / AI ---
    LLM_PROVIDER_NAME  = LLM_PROVIDER_NAME
    LLM_MODEL_NAME     = LLM_MODEL_NAME
    LLM_BASE_URL       = LLM_BASE_URL
    LLM_API_KEY        = LLM_API_KEY
    LLM_CLIENT_TYPE    = LLM_CLIENT_TYPE
    LLM_CONTEXT_WINDOW = LLM_CONTEXT_WINDOW
    LLM_JSON_MODE      = LLM_JSON_MODE
    LLM_PROFILE_META   = LLM_PROFILE_META
    MODEL_PROFILES     = MODEL_PROFILES
    LLM_PROVIDERS      = LLM_PROVIDERS
    LLM_TEMPERATURE    = float(os.getenv("LLM_TEMPERATURE", "0.3"))
    LLM_MAX_TOKENS     = int(os.getenv("LLM_MAX_TOKENS", "2048"))
    LLM_TIMEOUT        = int(os.getenv("LLM_TIMEOUT", "120"))

    # --- Whisper STT ---
    WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "medium")
    WHISPER_LANGUAGE   = os.getenv("WHISPER_LANGUAGE", "en")
    WHISPER_DEVICE     = os.getenv("WHISPER_DEVICE", "cpu")

    # --- File Uploads ---
    UPLOAD_FOLDER            = BASE_DIR / "uploads"
    MAX_CONTENT_LENGTH       = 500 * 1024 * 1024
    ALLOWED_AUDIO_EXTENSIONS = {"mp3", "wav", "m4a", "ogg", "flac", "mp4"}
    ALLOWED_DOC_EXTENSIONS   = {"pdf", "docx", "txt", "csv"}
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "bmp"}

    # --- Audit & Compliance ---
    AUDIT_LOG_ENABLED = True
    AUDIT_LOG_FILE    = BASE_DIR / "logs" / "audit.log"
    CJIS_MODE         = os.getenv("CJIS_MODE", "true").lower() == "true"
    PREA_COMPLIANCE   = os.getenv("PREA_COMPLIANCE", "true").lower() == "true"

    # --- Application ---
    APP_NAME      = "KEYSEC Nexus Intelligence"
    APP_VERSION   = "1.0.0"
    FACILITY_NAME = os.getenv("FACILITY_NAME", "Facility Name Not Set")
    FACILITY_ID   = os.getenv("FACILITY_ID", "UNKNOWN")
    TIMEZONE      = os.getenv("TIMEZONE", "America/Denver")
    DEBUG         = False
    TESTING       = False
    ITEMS_PER_PAGE = 25

    # --- Nexus / Link Analysis ---
    NEXUS_MAX_DEPTH           = int(os.getenv("NEXUS_MAX_DEPTH", "4"))
    NEXUS_MIN_EDGE_WEIGHT     = float(os.getenv("NEXUS_MIN_EDGE_WEIGHT", "1.0"))
    NEXUS_HIGH_RISK_THRESHOLD = float(os.getenv("NEXUS_HIGH_RISK_THRESHOLD", "7.5"))


class DevelopmentConfig(Config):
    DEBUG = True
    SQLALCHEMY_ECHO = False


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    WTF_CSRF_TIME_LIMIT   = 1800


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False


config_map = {
    "development": DevelopmentConfig,
    "production":  ProductionConfig,
    "testing":     TestingConfig,
}


def get_config() -> type:
    """Return the correct config class based on FLASK_ENV."""
    env = os.getenv("FLASK_ENV", "production").lower()
    return config_map.get(env, DevelopmentConfig)
