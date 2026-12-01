"""Configurable voice adapters (Bhashini, Whisper, Browser Web Speech fallback) for 22 scheduled Indian languages."""
from ..config import LANGUAGES_22, get_settings

settings = get_settings()


def voice_capabilities() -> dict:
    """Return honest speech-to-text and text-to-speech support matrix across all 22 scheduled languages + English."""
    return {
        "default_language": settings.DEFAULT_LANGUAGE,
        "providers_configured": {
            "bhashini": bool(settings.BHASHINI_API_KEY and settings.BHASHINI_USER_ID),
            "whisper": bool(settings.OPENAI_WHISPER_API_KEY),
            "browser_web_speech": True,
        },
        "languages": [
            {"code": code, **meta}
            for code, meta in LANGUAGES_22.items()
        ],
    }


async def transcribe_audio_adapter(language: str, text_hint: str | None = None) -> dict:
    """Adapter entry point for Bhashini ASR / Whisper ASR with explicit configuration status."""
    lang = language if language in LANGUAGES_22 else settings.DEFAULT_LANGUAGE
    if settings.BHASHINI_API_KEY and settings.BHASHINI_USER_ID:
        # Bhashini ULCA pipeline hook point when credentials are provided
        return {"provider": "bhashini", "language": lang, "status": "ready", "transcript": text_hint or ""}
    if settings.OPENAI_WHISPER_API_KEY:
        return {"provider": "whisper", "language": lang, "status": "ready", "transcript": text_hint or ""}
    return {
        "provider": "browser_web_speech_fallback",
        "language": lang,
        "bcp47": LANGUAGES_22[lang]["bcp47"],
        "browser_stt_support": LANGUAGES_22[lang]["browser_stt"],
        "note": "Server ASR keys (BHASHINI_API_KEY / OPENAI_WHISPER_API_KEY) not configured; using browser Web Speech API fallback.",
    }
