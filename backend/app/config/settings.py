"""Application configuration and 22-language metadata."""
from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


# All 22 scheduled Indian languages + English, with honest speech-adapter capability flags.
LANGUAGES_22: dict[str, dict[str, str]] = {
    "kn": {"name": "Kannada", "native": "ಕನ್ನಡ", "bcp47": "kn-IN", "browser_stt": "partial", "browser_tts": "partial", "bhashini": "adapter_ready", "whisper": "supported"},
    "en": {"name": "English", "native": "English", "bcp47": "en-IN", "browser_stt": "full", "browser_tts": "full", "bhashini": "adapter_ready", "whisper": "supported"},
    "hi": {"name": "Hindi", "native": "हिन्दी", "bcp47": "hi-IN", "browser_stt": "full", "browser_tts": "full", "bhashini": "adapter_ready", "whisper": "supported"},
    "ta": {"name": "Tamil", "native": "தமிழ்", "bcp47": "ta-IN", "browser_stt": "partial", "browser_tts": "partial", "bhashini": "adapter_ready", "whisper": "supported"},
    "te": {"name": "Telugu", "native": "తెలుగు", "bcp47": "te-IN", "browser_stt": "partial", "browser_tts": "partial", "bhashini": "adapter_ready", "whisper": "supported"},
    "ml": {"name": "Malayalam", "native": "മലയാളം", "bcp47": "ml-IN", "browser_stt": "partial", "browser_tts": "partial", "bhashini": "adapter_ready", "whisper": "supported"},
    "mr": {"name": "Marathi", "native": "मराठी", "bcp47": "mr-IN", "browser_stt": "partial", "browser_tts": "partial", "bhashini": "adapter_ready", "whisper": "supported"},
    "gu": {"name": "Gujarati", "native": "ગુજરાતી", "bcp47": "gu-IN", "browser_stt": "partial", "browser_tts": "partial", "bhashini": "adapter_ready", "whisper": "supported"},
    "bn": {"name": "Bengali", "native": "বাংলা", "bcp47": "bn-IN", "browser_stt": "partial", "browser_tts": "partial", "bhashini": "adapter_ready", "whisper": "supported"},
    "pa": {"name": "Punjabi", "native": "ਪੰਜਾਬੀ", "bcp47": "pa-IN", "browser_stt": "partial", "browser_tts": "partial", "bhashini": "adapter_ready", "whisper": "supported"},
    "or": {"name": "Odia", "native": "ଓଡ଼ିଆ", "bcp47": "or-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "partial"},
    "as": {"name": "Assamese", "native": "অসমীয়া", "bcp47": "as-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "partial"},
    "ur": {"name": "Urdu", "native": "اردو", "bcp47": "ur-IN", "browser_stt": "partial", "browser_tts": "partial", "bhashini": "adapter_ready", "whisper": "supported"},
    "kok": {"name": "Konkani", "native": "कोंकणी", "bcp47": "kok-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "unavailable"},
    "ks": {"name": "Kashmiri", "native": "कॉशुर", "bcp47": "ks-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "unavailable"},
    "mai": {"name": "Maithili", "native": "मैथिली", "bcp47": "mai-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "unavailable"},
    "mni": {"name": "Manipuri", "native": "ꯃꯩꯇꯩꯂꯣꯟ", "bcp47": "mni-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "unavailable"},
    "ne": {"name": "Nepali", "native": "नेपाली", "bcp47": "ne-IN", "browser_stt": "partial", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "partial"},
    "sa": {"name": "Sanskrit", "native": "संस्कृतम्", "bcp47": "sa-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "partial"},
    "sd": {"name": "Sindhi", "native": "سنڌي", "bcp47": "sd-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "partial"},
    "doi": {"name": "Dogri", "native": "डोगरी", "bcp47": "doi-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "unavailable"},
    "brx": {"name": "Bodo", "native": "बड़ो", "bcp47": "brx-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "unavailable"},
    "sat": {"name": "Santali", "native": "ᱥᱟᱱᱛᱟᱲᱤ", "bcp47": "sat-IN", "browser_stt": "unavailable", "browser_tts": "unavailable", "bhashini": "adapter_ready", "whisper": "unavailable"},
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "AgriConnect AI"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    SECRET_KEY: str = "dev-secret-change-in-production-agriconnect-2026"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    CORS_ORIGINS: str = "http://localhost:8000,http://127.0.0.1:8000,http://localhost:5173"

    DATABASE_URL: str = "sqlite:///./agriconnect.db"
    REDIS_URL: str = ""

    DEMO_MODE: bool = True
    DEMO_OTP: str = "123456"

    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_MB: int = 5

    LLM_PROVIDER: str = "anthropic"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-4-5"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    BHASHINI_API_KEY: str = ""
    BHASHINI_USER_ID: str = ""
    OPENAI_WHISPER_API_KEY: str = ""
    DEFAULT_LANGUAGE: str = "kn"

    BASE_DIR: Path = Path(__file__).resolve().parents[3]


@lru_cache
def get_settings() -> Settings:
    return Settings()
