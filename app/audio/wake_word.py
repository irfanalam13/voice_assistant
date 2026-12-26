import os
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import numpy as np
import sounddevice as sd

from openwakeword.model import Model


SAMPLE_RATE = 16000
FRAME_SAMPLES = 1280


class WakeWordError(RuntimeError):
    """Raised when wake-word configuration or runtime initialization fails."""


def _positive_float(
    environment: Mapping[str, str],
    name: str,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be a number.") from error
    if not minimum <= value <= maximum:
        raise ValueError(
            f"{name} must be between {minimum} and {maximum}."
        )
    return value


def _positive_int(
    environment: Mapping[str, str],
    name: str,
    default: int,
    minimum: int,
) -> int:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be an integer.") from error
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")
    return value


def _environment_bool(
    environment: Mapping[str, str],
    name: str,
    default: bool,
) -> bool:
    raw = environment.get(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false.")


@dataclass(frozen=True)
class WakeWordSettings:
    enabled: bool = True
    wake_word: str = "irru"
    threshold: float = 0.5
    cooldown_seconds: float = 2.0
    model_path: Path | None = None
    device: str = "cpu"

    @classmethod
    def from_environment(
        cls,
        environment: Mapping[str, str] | None = None,
    ) -> "WakeWordSettings":
        values = os.environ if environment is None else environment
        wake_word = values.get("IRRU_WAKE_WORD", "irru").strip().lower()
        if wake_word != "irru":
            raise ValueError(
                "IRRU_WAKE_WORD must be 'irru' in this project."
            )
        device = values.get("IRRU_WAKE_WORD_DEVICE", "cpu").strip().lower()
        if device != "cpu":
            raise ValueError("IRRU_WAKE_WORD_DEVICE must be 'cpu'.")
        model_path_raw = values.get("IRRU_WAKE_WORD_MODEL_PATH")
        model_path = Path(model_path_raw).expanduser() if model_path_raw else None
        return cls(
            enabled=_environment_bool(
                values,
                "IRRU_WAKE_WORD_ENABLED",
                True,
            ),
            wake_word=wake_word,
            threshold=_positive_float(
                values,
                "IRRU_WAKE_WORD_THRESHOLD",
                0.5,
                0.0,
                1.0,
            ),
            cooldown_seconds=_positive_float(
                values,
                "IRRU_WAKE_WORD_COOLDOWN_SECONDS",
                2.0,
                0.0,
                300.0,
            ),
            model_path=model_path,
            device=device,
        )


class WakeWordDetector:
    """Own an openWakeWord model and microphone stream for one detection."""

    def __init__(
        self,
        settings: WakeWordSettings,
        model_factory=Model,
        input_stream_factory=sd.InputStream,
        monotonic=time.monotonic,
    ) -> None:
        self.settings = settings
        self.model_factory = model_factory
        self.input_stream_factory = input_stream_factory
        self.monotonic = monotonic
        self.model = None
        self.last_detection_at: float | None = None

    def load(self) -> None:
        if not self.settings.enabled:
            return
        if self.settings.model_path is None:
            raise WakeWordError(
                "IRRU_WAKE_WORD_MODEL_PATH is required; no verified "
                "IRRU wake-word model is bundled."
            )
        if not self.settings.model_path.is_file():
            raise WakeWordError(
                f"IRRU wake-word model not found: "
                f"{self.settings.model_path}"
            )
        try:
            self.model = self.model_factory(
                wakeword_model_paths=[str(self.settings.model_path)]
            )
        except Exception as error:
            raise WakeWordError(
                f"Could not load IRRU wake-word model: {error}"
            ) from error

    def _cooldown_elapsed(self, now: float) -> bool:
        return (
            self.last_detection_at is None
            or now - self.last_detection_at
            >= self.settings.cooldown_seconds
        )

    def listen(
        self,
        shutdown_event: Event | None = None,
    ) -> bool:
        if not self.settings.enabled:
            raise WakeWordError("Wake-word detection is disabled.")
        if self.model is None:
            raise WakeWordError("Wake-word model is not loaded.")

        stream = None
        try:
            stream = self.input_stream_factory(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=FRAME_SAMPLES,
            )
            stream.start()
            while shutdown_event is None or not shutdown_event.is_set():
                samples, overflowed = stream.read(FRAME_SAMPLES)
                if overflowed:
                    continue
                audio = np.asarray(samples, dtype=np.int16).reshape(-1)
                predictions = self.model.predict(audio)
                for score in predictions.values():
                    now = self.monotonic()
                    if (
                        float(score) >= self.settings.threshold
                        and self._cooldown_elapsed(now)
                    ):
                        self.last_detection_at = now
                        return True
            return False
        finally:
            if stream is not None:
                stream.close()


__all__ = [
    "WakeWordDetector",
    "WakeWordError",
    "WakeWordSettings",
]
