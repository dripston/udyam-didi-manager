"""Voice and translation for the seller app: Sarvam TTS and Sarvam Translate, both cached on disk
so repeating a card or a label never spends credits twice."""
import hashlib
import json
import logging
import base64
import os
import threading

import httpx

from .. import config
from . import sarvam_http

log = logging.getLogger("didi.speech")
CACHE = config.DB_PATH.parent / "speech_cache"
TTS_MODEL = config.env("DIDI_TTS_MODEL", "bulbul:v3")
TTS_SPEAKER = config.env("DIDI_TTS_SPEAKER", "kavya")
LANGS = ("en-IN", "hi-IN", "bn-IN", "gu-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN")


def _key(*parts) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:24]


PACE = 1.2        # 0.95 sounded slow to listeners; 1.2 is brisk but still clear


def tts(text: str, language: str) -> bytes | None:
    text = " ".join(text.split())[:1500]
    if not text or language not in LANGS or not config.SARVAM_API_KEY:
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    # 16 kHz MP3: 2.5x smaller than the default WAV and a little faster to make; fine for a voice
    f = CACHE / f"tts_{_key(TTS_MODEL, TTS_SPEAKER, language, text, 'mp3-16k', str(PACE))}.mp3"
    if f.exists():
        return f.read_bytes()
    try:
        r = sarvam_http.post("https://api.sarvam.ai/text-to-speech",
                       headers={"api-subscription-key": config.SARVAM_API_KEY},
                       json={"text": text, "target_language_code": language, "speaker": TTS_SPEAKER,
                             "model": TTS_MODEL, "pace": PACE,
                             "speech_sample_rate": 16000, "output_audio_codec": "mp3"}, timeout=30)
        if r.status_code >= 300:
            log.warning("tts failed %s: %s", r.status_code, r.text[:300])
            return None
        audio = base64.b64decode(r.json()["audios"][0])
        f.write_bytes(audio)
        return audio
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        log.warning("tts error: %s", e)
        return None


_lock = threading.Lock()
_mem: dict | None = None


def _cache() -> dict:
    """Translations cached in memory and on disk. A damaged file is ignored, never fatal."""
    global _mem
    if _mem is None:
        f = CACHE / "translations.json"
        try:
            _mem = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        except (OSError, ValueError):
            log.warning("translation cache unreadable; starting fresh")
            _mem = {}
    return _mem


def translate(text: str, language: str) -> str:
    if not text or language == "en-IN" or language not in LANGS:
        return text
    CACHE.mkdir(parents=True, exist_ok=True)
    k = _key(language, text)
    with _lock:
        hit = _cache().get(k)
    if hit:
        return hit
    from .messaging import translate as sarvam_translate
    out = sarvam_translate(text, language)
    if out != text:
        with _lock:
            cache = _cache()
            cache[k] = out
            tmp = CACHE / f"translations.{os.getpid()}.tmp"
            tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, CACHE / "translations.json")   # atomic: readers never see half a file
    return out
