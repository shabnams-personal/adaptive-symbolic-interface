"""
Generate the six voice preview MP3s for the onboarding screen.

Usage:
    cd backend
    source venv/bin/activate
    python scripts/generate_voice_samples.py

Output: ../frontend/public/voice-samples/{voice}.mp3
Requires: GOOGLE_TTS_API_KEY in .env
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

from app.config import get_settings
from app.services.tts_service import VOICES, _synthesize

SAMPLE = (
    "<speak>Hello. This is a preview of how your sessions will sound. "
    "I'm here to support you through your treatment today.<break time=\"1s\"/> "
    "Take a moment.</speak>"
)

output_dir = os.path.join(
    os.path.dirname(__file__), "..", "..", "frontend", "public", "voice-samples"
)
os.makedirs(output_dir, exist_ok=True)

api_key = get_settings().google_tts_api_key
if not api_key:
    raise SystemExit("GOOGLE_TTS_API_KEY is not set in backend/.env")

for voice_id, voice_name in VOICES.items():
    out_path = os.path.join(output_dir, f"{voice_id}.mp3")
    print(f"  Generating {voice_id}.mp3 ({voice_name})...")
    audio = _synthesize(SAMPLE, voice_name, api_key)
    with open(out_path, "wb") as f:
        f.write(audio)
    print(f"  Saved {voice_id}.mp3")

print("Done! Voice samples are in frontend/public/voice-samples/")
