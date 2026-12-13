"""
Text-to-speech using Google Cloud TTS (Chirp 3 HD).

The engine timeline is speech segments and explicit pauses. Pauses become SSML
<break> tags so the silence is part of the synthesized audio, not a gap we
splice in afterwards. Requests are capped at 5,000 bytes, so a long script is
split at segment boundaries and the MP3s are joined.
"""

from __future__ import annotations

import base64
import html
import io
import logging
import os

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

MEDIA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "media", "sessions")
TTS_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
# Stay under Google's 5,000-byte request limit once <speak> wrappers are added.
SSML_BYTE_LIMIT = 4500
# One <break> is kept to 10s; longer pauses are several breaks in a row.
MAX_BREAK_S = 10

# Short id stored on the profile -> Chirp 3 HD voice name.
VOICES = {
    "leda": "en-US-Chirp3-HD-Leda",
    "aoede": "en-US-Chirp3-HD-Aoede",
    "kore": "en-US-Chirp3-HD-Kore",
    "charon": "en-US-Chirp3-HD-Charon",
    "fenrir": "en-US-Chirp3-HD-Fenrir",
    "puck": "en-US-Chirp3-HD-Puck",
}
DEFAULT_VOICE = "leda"
# Older stored voice ids still map onto the Chirp 3 HD voices.
LEGACY_VOICES = {
    "alloy": "leda",
    "nova": "aoede",
    "shimmer": "kore",
    "echo": "charon",
    "onyx": "fenrir",
    "fable": "puck",
}


def resolve_voice(voice: str | None) -> str:
    """Map a stored or submitted voice to a known id. Unknown values become the default."""
    key = (voice or "").strip().lower()
    key = LEGACY_VOICES.get(key, key)
    return key if key in VOICES else DEFAULT_VOICE


def get_audio_path(session_id: str) -> str:
    os.makedirs(MEDIA_DIR, exist_ok=True)
    return os.path.join(MEDIA_DIR, f"{session_id}.mp3")


def _break_ssml(seconds: float) -> str:
    remaining = seconds
    parts: list[str] = []
    while remaining > 0.05:
        chunk = min(remaining, MAX_BREAK_S)
        remaining -= chunk
        rendered = f"{chunk:.3f}".rstrip("0").rstrip(".")
        parts.append(f'<break time="{rendered}s"/>')
    return "".join(parts)


def _piece_ssml(item: dict) -> str:
    say = item.get("say")
    if isinstance(say, str) and say.strip():
        return html.escape(say.strip())
    pause = item.get("pause_s")
    if isinstance(pause, (int, float)) and pause > 0:
        return _break_ssml(float(pause))
    return ""


def _wrap(inner: str) -> str:
    return f"<speak>{inner}</speak>"


def build_ssml_chunks(timeline: list[dict]) -> list[str]:
    """Pack the timeline into SSML documents under the request size limit."""
    pieces: list[str] = []
    for item in timeline:
        piece = _piece_ssml(item)
        if not piece:
            continue
        if len(_wrap(piece).encode()) > SSML_BYTE_LIMIT and item.get("say"):
            pieces.extend(_split_say(item["say"]))
        else:
            pieces.append(piece)

    chunks: list[str] = []
    current: list[str] = []
    size = len(_wrap("").encode())
    for piece in pieces:
        piece_size = len(piece.encode())
        if current and size + piece_size > SSML_BYTE_LIMIT:
            chunks.append(_wrap("".join(current)))
            current = []
            size = len(_wrap("").encode())
        current.append(piece)
        size += piece_size
    if current:
        chunks.append(_wrap("".join(current)))
    return chunks


def _split_say(text: str) -> list[str]:
    """Split one long spoken line so each piece fits in a request."""
    words = html.escape(text.strip()).split()
    parts: list[str] = []
    current = ""
    limit = SSML_BYTE_LIMIT - len(_wrap("").encode())
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate.encode()) > limit and current:
            parts.append(current)
            current = word
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def _synthesize(ssml: str, voice_name: str, api_key: str) -> bytes:
    response = httpx.post(
        TTS_URL,
        params={"key": api_key},
        json={
            "input": {"ssml": ssml},
            "voice": {"languageCode": "en-US", "name": voice_name},
            "audioConfig": {"audioEncoding": "MP3"},
        },
        timeout=180,
    )
    if response.status_code >= 400:
        detail = response.text[:500]
        raise RuntimeError(f"Google TTS failed ({response.status_code}): {detail}")
    content = response.json().get("audioContent")
    if not content:
        raise RuntimeError("Google TTS returned no audio")
    return base64.b64decode(content)


def _write_mp3(parts: list[bytes], out_path: str) -> None:
    if len(parts) == 1:
        with open(out_path, "wb") as f:
            f.write(parts[0])
        return
    try:
        from pydub import AudioSegment

        combined = AudioSegment.empty()
        for part in parts:
            combined += AudioSegment.from_mp3(io.BytesIO(part))
        combined.export(out_path, format="mp3")
    except Exception as exc:
        logger.warning("Could not join MP3s with pydub (%s); appending bytes. Install ffmpeg for clean joins.", exc)
        with open(out_path, "wb") as f:
            for part in parts:
                f.write(part)


def generate_session_audio(session_id: str, timeline: list[dict], voice: str) -> str:
    """Synthesize the full session, including engine pauses. Returns the MP3 path."""
    settings = get_settings()
    if not settings.google_tts_api_key:
        raise RuntimeError("GOOGLE_TTS_API_KEY is not set")

    voice_id = resolve_voice(voice)
    chunks = build_ssml_chunks(timeline)
    if not chunks:
        raise RuntimeError("Script has nothing to speak")

    pause_s = sum(float(item["pause_s"]) for item in timeline if item.get("pause_s"))
    logger.info(
        "Google TTS: voice=%s chunks=%d pause_s=%.0f", voice_id, len(chunks), pause_s
    )
    parts = [_synthesize(ssml, VOICES[voice_id], settings.google_tts_api_key) for ssml in chunks]
    out_path = get_audio_path(session_id)
    _write_mp3(parts, out_path)
    return out_path
