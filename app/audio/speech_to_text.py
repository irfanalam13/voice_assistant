
from pathlib import Path

from faster_whisper import WhisperModel

MODEL_SIZE = "medium"

# Load once and reuse the model.
_model = None


def get_model() -> WhisperModel:
    global _model

    if _model is None:
        print(f"Loading Whisper {MODEL_SIZE} model for the first time...")

        _model = WhisperModel(
            MODEL_SIZE,
            device="cpu",
            compute_type="int8",
            cpu_threads=4,
        )

    return _model


def transcribe_audio(audio_path: str | Path) -> str:
    """Convert an audio file into text using Whisper."""

    path = Path(audio_path)

    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    model = get_model()

    segments, info = model.transcribe(
        str(path),
        language="en",
        beam_size=5,
        initial_prompt=None,
        vad_filter=False,
        condition_on_previous_text=False,
    )

    # Whisper returns a generator; consume it to perform transcription.
    segments = list(segments)

    text = " ".join(
        segment.text.strip()
        for segment in segments
    )

    print(f"Detected language: {info.language}")

    if not text.strip():
        raise ValueError("No speech detected in the audio.")

    return text.strip()
