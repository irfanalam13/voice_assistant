
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from faster_whisper import WhisperModel

from app.performance import measure_stage


DOMAIN_INITIAL_PROMPT = (
    "IRRU voice assistant desktop control. "
    "IRRU, desktop control, mouse, keyboard, type text, press Enter, "
    "click, scroll, drag."
)
DOMAIN_HOTWORDS = (
    "IRRU desktop control mouse keyboard type text press Enter "
    "click scroll drag"
)


def _positive_int(
    environ: Mapping[str, str],
    name: str,
    default: int,
) -> int:
    value = environ.get(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as error:
        raise ValueError(f"{name} must be a positive integer.") from error
    if parsed <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return parsed


def _environment_bool(
    environ: Mapping[str, str],
    name: str,
    default: bool,
) -> bool:
    value = environ.get(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value.")


@dataclass(frozen=True)
class WhisperSettings:
    """Validated Faster-Whisper model and transcription settings."""

    model_size: str = "medium"
    device: str = "cpu"
    compute_type: str = "int8"
    cpu_threads: int = 4
    beam_size: int = 5
    vad_filter: bool = False
    language: str = "en"

    @classmethod
    def from_environment(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> "WhisperSettings":
        """Read supported settings, preserving the established defaults."""
        values = os.environ if environ is None else environ
        model_size = values.get("WHISPER_MODEL_SIZE", "medium").strip()
        device = values.get("WHISPER_DEVICE", "cpu").strip().lower()
        compute_type = values.get("WHISPER_COMPUTE_TYPE", "int8").strip().lower()
        language = values.get("WHISPER_LANGUAGE", "en").strip()

        if not model_size:
            raise ValueError("WHISPER_MODEL_SIZE cannot be empty.")
        if device not in {"cpu", "cuda", "auto"}:
            raise ValueError("WHISPER_DEVICE must be cpu, cuda, or auto.")
        if compute_type not in {
            "auto",
            "default",
            "int8",
            "int8_float16",
            "int8_float32",
            "int16",
            "float16",
            "float32",
            "bfloat16",
        }:
            raise ValueError("WHISPER_COMPUTE_TYPE is not supported.")
        if not language:
            raise ValueError("WHISPER_LANGUAGE cannot be empty.")

        return cls(
            model_size=model_size,
            device=device,
            compute_type=compute_type,
            cpu_threads=_positive_int(values, "WHISPER_CPU_THREADS", 4),
            beam_size=_positive_int(values, "WHISPER_BEAM_SIZE", 5),
            vad_filter=_environment_bool(
                values,
                "WHISPER_VAD_FILTER",
                False,
            ),
            language=language,
        )


SETTINGS = WhisperSettings.from_environment()
MODEL_SIZE = SETTINGS.model_size
DEVICE = SETTINGS.device
COMPUTE_TYPE = SETTINGS.compute_type
CPU_THREADS = SETTINGS.cpu_threads
BEAM_SIZE = SETTINGS.beam_size
VAD_FILTER = SETTINGS.vad_filter
LANGUAGE = SETTINGS.language

# Load once and reuse the model.
_model: WhisperModel | None = None


def get_model() -> WhisperModel:
    global _model

    if _model is None:
        print(f"Loading Whisper {MODEL_SIZE} model for the first time...")

        with measure_stage("whisper_model_load"):
            _model = WhisperModel(
                MODEL_SIZE,
                device=DEVICE,
                compute_type=COMPUTE_TYPE,
                cpu_threads=CPU_THREADS,
            )

    return _model


def transcribe_audio(audio_path: str | Path) -> str:
    """Convert an audio file into text using Whisper."""

    path = Path(audio_path)

    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    model = get_model()

    with measure_stage("speech_transcription"):
        segments, info = model.transcribe(
            str(path),
            language=LANGUAGE,
            beam_size=BEAM_SIZE,
            initial_prompt=DOMAIN_INITIAL_PROMPT,
            hotwords=DOMAIN_HOTWORDS,
            vad_filter=VAD_FILTER,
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
