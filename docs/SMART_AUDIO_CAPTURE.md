# Smart audio capture

Jarvis uses 16 kHz mono PCM streaming with `webrtcvad-wheels`, a CPU-only
WebRTC VAD implementation. It is frame based, lightweight, and does not require
PyTorch or cloud speech recognition.

## Capture behavior

After Enter is pressed, capture starts from the default `sounddevice` input.
Thirty-millisecond frames are checked with WebRTC VAD. A pre-roll queue
preserves audio immediately before speech is detected. Recording continues
through normal short pauses, then ends after configured trailing silence.
Capture is bounded by maximum duration and maximum speech wait time.

The fixed `record_audio(output_path, duration=5)` API remains available.
When `AUDIO_VAD_ENABLED=false`, the voice assistant uses fixed-duration capture.
When enabled, the assistant uses `record_until_silence()`.

## Environment settings

Copy `.env.example` when creating a local `.env`. Defaults:

| Setting | Default | Purpose |
| --- | --- | --- |
| `AUDIO_VAD_ENABLED` | `true` | Enable smart capture |
| `AUDIO_VAD_MODE` | `2` | WebRTC aggressiveness 0–3 |
| `AUDIO_SILENCE_DURATION_MS` | `1020` | Trailing silence required to stop |
| `AUDIO_MAX_RECORDING_SECONDS` | `30` | Maximum recording from speech start |
| `AUDIO_WAIT_FOR_SPEECH_SECONDS` | `10` | Maximum wait for speech |
| `AUDIO_PRE_ROLL_MS` | `300` | Audio retained before speech start |
| `AUDIO_MIN_SPEECH_MS` | `210` | Minimum accepted voiced duration |

Frame-duration-sensitive values must be multiples of 30 ms. Invalid booleans,
ranges, and frame alignment are rejected during settings initialization.

Start at mode 2 and 1020 ms trailing silence. Lower mode values are less
aggressive and may accept more background noise; higher values are more
aggressive and may cut quiet speech. Increase trailing silence for slower
phrasing and pauses. Decrease it for faster turn-taking.

## Run and troubleshoot

```bash
cp .env.example .env
uv sync
uv run python voice_main.py
```

Press Enter to listen, speak, and wait for automatic silence termination.
Enter `q` or `quit` at the prompt to exit.

If no input device is found, verify PulseAudio/PipeWire and ALSA:

```bash
pactl list short sources
python -c "import sounddevice as sd; print(sd.query_devices())"
```

When possible, run in a quiet room, select the intended microphone with your
desktop audio settings, and test speech at a normal distance and volume.
Background fans, keyboard noise, or speaker echo can affect VAD classification.
For speaker feedback tests, lower speaker volume or use headphones.

## Real hardware check

One local check synchronized short Piper playback and the default microphone:

- Smart capture wall time was 8.448 s.
- Reported capture time was 8.412 s.
- Speech was first detected 0.220 s after capture started.
- Recorded 280 30 ms frames (8.400 s).
- Microphone startup and per-frame VAD overhead are included in the running
  assistant performance session when enabled.
- This was an acoustic speaker/microphone environment, not a
  transcription-quality or repeated timing benchmark.

The measured run should not be interpreted as guaranteed latency. Results
depend on room acoustics, microphone selection, playback volume, VAD mode,
background noise, and trailing-silence settings.

## Test

Hardware-dependent tests are mocked:

```bash
uv run pytest -v tests/test_recorder.py tests/test_voice_assistant.py
```

Real capture can be smoke-tested without Whisper or Ollama:

```bash
uv run python - <<'PY'
from app.audio.recorder import record_until_silence
record_until_silence('/tmp/jarvis-smart-capture.wav')
PY
```
