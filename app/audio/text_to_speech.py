
from io import BytesIO
from pathlib import Path
import wave

import soundfile as sf
import sounddevice as sd

from app.performance import measure_stage
from piper_tts import PiperVoice

BASE_DIR = Path(__file__).resolve().parents[2]

VOICE_MODEL = (
    BASE_DIR
    / "models"
    / "voices"
    / "en_US-lessac-medium.onnx"
)

OUTPUT_PATH = Path("/tmp/jarvis-response.wav")

_voice = None


def get_voice() -> PiperVoice:
    global _voice

    if _voice is None:
        if not VOICE_MODEL.exists():
            raise FileNotFoundError(
                f"Voice model not found: {VOICE_MODEL}"
            )

        print("Loading Piper voice model...")
        with measure_stage("piper_model_load"):
            _voice = PiperVoice.load(str(VOICE_MODEL))

    return _voice


def speak(text: str) -> Path:
    if not text.strip():
        raise ValueError("Cannot generate speech from empty text.")

    voice = get_voice()

    # Generate speech and save it
    audio_buffer = BytesIO()
    with measure_stage("piper_synthesis"):
        with wave.open(audio_buffer, "wb") as wav_file:
            voice.synthesize_wav(text, wav_file)

    audio_data = audio_buffer.getvalue()
    with measure_stage("tts_audio_file_write"):
        OUTPUT_PATH.write_bytes(audio_data)

    print(f"Speech generated: {OUTPUT_PATH}")

    audio_buffer.seek(0)
    with measure_stage("tts_audio_decode"):
        audio, sample_rate = sf.read(audio_buffer, dtype="float32")

    # Play audio through laptop speakers
    print("Jarvis is speaking now...")

    with measure_stage("audio_playback"):
        sd.play(audio, sample_rate)
        sd.wait()

    print("Speech playback completed.")

    return OUTPUT_PATH
