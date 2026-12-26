
import os
import time
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
import sounddevice as sd
import soundfile as sf
import webrtcvad

from app.performance import measure_stage


SAMPLE_RATE = 16000
CHANNELS = 1
FRAME_DURATION_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_DURATION_MS // 1000


class NoSpeechError(RuntimeError):
    """Raised when capture ends without meaningful user speech."""


class VadDetector(Protocol):
    def is_speech(self, frame: bytes, sample_rate: int) -> bool:
        ...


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
    raise ValueError(f"{name} must be true or false.")


def _environment_int(
    environ: Mapping[str, str],
    name: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    value = environ.get(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as error:
        raise ValueError(f"{name} must be an integer.") from error
    if parsed < minimum or parsed > maximum:
        raise ValueError(
            f"{name} must be between {minimum} and {maximum}."
        )
    return parsed


@dataclass(frozen=True)
class AudioSettings:
    """Validated streaming capture and WebRTC VAD settings."""

    vad_enabled: bool = True
    vad_mode: int = 2
    silence_duration_ms: int = 1020
    max_recording_seconds: int = 30
    wait_for_speech_seconds: int = 10
    pre_roll_ms: int = 300
    min_speech_ms: int = 210

    @classmethod
    def from_environment(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> "AudioSettings":
        values = os.environ if environ is None else environ
        vad_mode = _environment_int(values, "AUDIO_VAD_MODE", 2, 0, 3)
        silence_duration_ms = _environment_int(
            values, "AUDIO_SILENCE_DURATION_MS", 1020, 30, 5000
        )
        max_recording_seconds = _environment_int(
            values, "AUDIO_MAX_RECORDING_SECONDS", 30, 1, 300
        )
        wait_for_speech_seconds = _environment_int(
            values, "AUDIO_WAIT_FOR_SPEECH_SECONDS", 10, 1, 300
        )
        pre_roll_ms = _environment_int(
            values, "AUDIO_PRE_ROLL_MS", 300, 0, 3000
        )
        min_speech_ms = _environment_int(
            values, "AUDIO_MIN_SPEECH_MS", 210, 30, 30000
        )
        if pre_roll_ms % FRAME_DURATION_MS != 0:
            raise ValueError("AUDIO_PRE_ROLL_MS must be a multiple of 30.")
        if silence_duration_ms % FRAME_DURATION_MS != 0:
            raise ValueError(
                "AUDIO_SILENCE_DURATION_MS must be a multiple of 30."
            )
        if min_speech_ms % FRAME_DURATION_MS != 0:
            raise ValueError("AUDIO_MIN_SPEECH_MS must be a multiple of 30.")

        return cls(
            vad_enabled=_environment_bool(
                values, "AUDIO_VAD_ENABLED", True
            ),
            vad_mode=vad_mode,
            silence_duration_ms=silence_duration_ms,
            max_recording_seconds=max_recording_seconds,
            wait_for_speech_seconds=wait_for_speech_seconds,
            pre_roll_ms=pre_roll_ms,
            min_speech_ms=min_speech_ms,
        )


AUDIO_SETTINGS = AudioSettings.from_environment()


def _create_vad(settings: AudioSettings) -> webrtcvad.Vad:
    vad = webrtcvad.Vad(settings.vad_mode)
    return vad


def _write_wav(output_path: Path, frames: list[bytes]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    audio = np.frombuffer(b"".join(frames), dtype=np.int16)
    sf.write(
        output_path,
        audio,
        SAMPLE_RATE,
        subtype="PCM_16",
    )


def _capture_until_silence(
    stream,
    vad: VadDetector,
    settings: AudioSettings,
    output_path: Path,
    monotonic=time.monotonic,
) -> tuple[Path, dict[str, float]]:
    """Capture frames until trailing silence, returning only timing metadata."""
    pre_roll_frames = settings.pre_roll_ms // FRAME_DURATION_MS
    pre_roll: deque[bytes] = deque(maxlen=pre_roll_frames)
    recording: list[bytes] = []
    started = False
    silence_ms = 0
    voiced_ms = 0
    capture_started = monotonic()
    speech_started: float | None = None

    while True:
        now = monotonic()
        if started and speech_started is not None:
            if now - speech_started >= settings.max_recording_seconds:
                break
        elif now - capture_started >= settings.wait_for_speech_seconds:
            raise NoSpeechError("No speech detected before the wait timeout.")

        samples, overflowed = stream.read(FRAME_SAMPLES)
        if (
            started
            and speech_started is not None
            and monotonic() - speech_started >= settings.max_recording_seconds
        ):
            break
        if overflowed:
            print("Warning: Microphone input overflowed.")
        if len(samples) != FRAME_SAMPLES:
            raise RuntimeError("Microphone returned an incomplete audio frame.")

        frame = np.asarray(samples, dtype=np.int16).reshape(-1).tobytes()
        if len(frame) != FRAME_SAMPLES * 2:
            raise RuntimeError("Microphone returned an invalid PCM frame.")

        with measure_stage("vad_frame_processing"):
            is_speech = vad.is_speech(frame, SAMPLE_RATE)

        if not started:
            if is_speech:
                started = True
                speech_started = monotonic()
                recording.extend(pre_roll)
                recording.append(frame)
                voiced_ms += FRAME_DURATION_MS
            else:
                pre_roll.append(frame)
            continue

        recording.append(frame)
        if is_speech:
            voiced_ms += FRAME_DURATION_MS
            silence_ms = 0
        else:
            silence_ms += FRAME_DURATION_MS
            if silence_ms >= settings.silence_duration_ms:
                break

    if not started:
        raise NoSpeechError("No speech detected.")
    if voiced_ms < settings.min_speech_ms:
        raise NoSpeechError("Speech was too short.")

    capture_ended = monotonic()
    with measure_stage("recording_file_write"):
        _write_wav(output_path, recording)

    return output_path, {
        "capture_seconds": capture_ended - capture_started,
        "speech_detection_seconds": (
            0.0
            if speech_started is None
            else speech_started - capture_started
        ),
        "vad_frame_ms": float(FRAME_DURATION_MS),
        "recorded_frames": float(len(recording)),
    }


def record_until_silence(output_path: str | Path) -> Path:
    """Stream microphone audio and stop after trailing silence."""
    output_path = Path(output_path)
    settings = AUDIO_SETTINGS

    print("\nListening... Speak naturally.")
    vad = _create_vad(settings)
    stream = None
    try:
        with measure_stage("microphone_startup"):
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=FRAME_SAMPLES,
            )
            stream.start()

        with measure_stage("microphone_capture"):
            captured_path, timings = _capture_until_silence(
                stream,
                vad,
                settings,
                output_path,
            )
        print(
            "[performance] smart capture "
            f"capture={timings['capture_seconds']:.3f}s "
            f"speech_detection={timings['speech_detection_seconds']:.3f}s "
            f"frames={int(timings['recorded_frames'])}"
        )
        return captured_path
    finally:
        if stream is not None:
            stream.close()


def record_audio(
    output_path: str | Path,
    duration: int = 5,
) -> Path:
    """Record microphone audio and save it as a WAV file."""

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"\nRecording for {duration} seconds...")
    print("Speak now!")

    with measure_stage("microphone_capture"):
        audio = sd.rec(
            frames=int(duration * SAMPLE_RATE),
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
        )

        sd.wait()

    with measure_stage("recording_file_write"):
        sf.write(
            output_path,
            audio,
            SAMPLE_RATE,
            subtype="PCM_16",
        )

    print(f"Recording saved: {output_path}")

    return output_path
