
from pathlib import Path
import wave

import soundfile as sf
import sounddevice as sd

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
        _voice = PiperVoice.load(str(VOICE_MODEL))

    return _voice


def speak(text: str) -> Path:
    if not text.strip():
        raise ValueError("Cannot generate speech from empty text.")

    voice = get_voice()

    # Generate speech and save it
    with wave.open(str(OUTPUT_PATH), "wb") as wav_file:
        voice.synthesize_wav(text, wav_file)

    print(f"Speech generated: {OUTPUT_PATH}")

    # Load generated audio
    audio, sample_rate = sf.read(
        str(OUTPUT_PATH),
        dtype="float32",
    )

    # Play audio through laptop speakers
    print("Jarvis is speaking now...")

    sd.play(audio, sample_rate)
    sd.wait()

    print("Speech playback completed.")

    return OUTPUT_PATH
