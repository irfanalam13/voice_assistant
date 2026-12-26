
from pathlib import Path

import sounddevice as sd
import soundfile as sf

from app.performance import measure_stage


SAMPLE_RATE = 16000
CHANNELS = 1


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
