# Voice performance

IRRU voice-performance checks and smart capture documentation do not imply
wake-word detection. The project phrase is `irru`, but wake-word recognition
is a separate feature not implemented in this phase.

Smart capture timing and configuration are documented in
[SMART_AUDIO_CAPTURE.md](SMART_AUDIO_CAPTURE.md). Capture remains separate from
Whisper transcription and does not change Whisper Medium/int8/beam-5 defaults.

## Timing report

Each voice turn prints one `[performance]` summary containing stage durations,
call counts, total turn time, and the slowest non-inclusive stage. Startup
initialization is reported separately. The report records timing names only;
it does not include transcriptions, responses, facts, or prompts.

`microphone_capture` measures from the audio-record request through completion
of capture. `recording_file_write` is separate. `interaction_total` includes
recording, processing, synthesis, and playback; `processing_after_recording`
is reported as an inclusive duration. Inclusive stages overlap their child
stages and should not be added together. On the first turn, Whisper/Piper model
loading and the first Ollama request are visible; compare later turns for
warm-process timings.

## Configuration

Settings are read when the voice app starts (including values from `.env`):

| Variable | Default | Purpose |
| --- | --- | --- |
| `WHISPER_MODEL_SIZE` | `medium` | Faster-Whisper model or local model path |
| `WHISPER_DEVICE` | `cpu` | `cpu`, `cuda`, or `auto`; CPU remains the default |
| `WHISPER_COMPUTE_TYPE` | `int8` | CTranslate2 compute type |
| `WHISPER_CPU_THREADS` | `4` | CPU threads used by Faster-Whisper |
| `WHISPER_BEAM_SIZE` | `5` | Whisper beam search size |
| `WHISPER_VAD_FILTER` | `false` | Enable Faster-Whisper VAD filtering |
| `WHISPER_LANGUAGE` | `en` | Expected transcription language |
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Local Ollama request timeout |
| `OLLAMA_NUM_CTX` | `3072` | Ollama context size; existing history is retained |
| `OLLAMA_NUM_PREDICT` | `512` | Maximum generated tokens |
| `OLLAMA_KEEP_ALIVE` | `5m` | Keep the local model loaded between turns |

The defaults preserve the existing recognition and response settings. Lower
beam or token limits can reduce latency but may affect transcription or answer
quality; compare them with representative recordings before adopting them.

## Reproducible local benchmark

Ensure the local Ollama server has the configured chat and embedding models
available, then run:

```bash
uv run python voice_main.py
```

At each prompt, press Enter and say the same short, fixed phrase (for example,
“What is a semaphore in programming?”). Record the first turn separately from
subsequent turns; the first can include model loading. The per-turn report
separates capture, transcription, memory, fact extraction, routing, Ollama,
Piper synthesis, and playback. Repeat each setting several times under similar
conditions and compare medians rather than a single run.

To compare Whisper beam settings without changing project defaults, run
separate processes:

```bash
WHISPER_BEAM_SIZE=5 uv run python voice_main.py
WHISPER_BEAM_SIZE=1 uv run python voice_main.py
```

Use the same microphone, phrase, and environment for each run. Assess both
transcription correctness and warm-turn latency; the single synthetic phrase
measured during this milestone is not a representative quality corpus.

## Initial measured baseline

Measurements below were taken before optimization using the local cached
Medium/int8 Whisper model, local Ollama models, Piper-generated synthetic input,
and a temporary SQLite database. No microphone capture or speaker playback was
performed, so these are not claimed as real end-to-end interactive timings.

| Stage | Measured |
| --- | ---: |
| Whisper model load, first process run | 7.386 s |
| Whisper transcription, beam 5, first run | 8.523 s |
| Whisper transcription, beam 5, repeated run | 8.630 s |
| Whisper transcription, beam 1, same sample | 8.228 s |
| Piper model load | 0.598 s |
| Piper synthesis of the long generated response | 9.765 s |
| First Ollama chat request | 44.913 s |
| Next Ollama chat request | 38.447 s |
| Regex fact-extraction path | below 0.001 s |
| Ollama fact extraction for a statement | 8.467 s |
| SQLite initialization/integrity check | about 0.001 s per call |
| Saving a 1,800-character assistant message, including embedding | 0.842 s |

Whisper returned the exact reference text at both beam sizes for this one
synthetic sample. The small latency difference is insufficient evidence to
lower the default beam size. Ollama output length and service/model warm state
varied between calls, so those request measurements are directional rather
than a controlled before/after comparison.

The assistant-embedding optimization was measured separately with the same
fixed 1,800-character reply and temporary database: saving it with the original
embedding call took 0.842 s; after the change, persistence took 0.000555 s and
stored one fewer, unused reply embedding. This measures the removed local
embedding request, not a complete voice turn.

For one short synthesized WAV, decoding the same audio samples from disk took
0.000496 s and decoding them from memory took 0.000367 s. The audio arrays were
identical. This confirms the TTS file-read removal is correct, though the
measured savings are small compared with synthesis time.

The timing report was also exercised on a synthetic calculator turn: total
processing was 12.875 s, with 8.602 s transcription and 4.043 s Whisper load.
Recording, speaker playback, and fact extraction were bypassed, so this is an
instrumentation check, not an end-to-end user-turn benchmark.

## Measured real-hardware and service checks

These checks used the local CPU, default audio devices, cached Medium/int8
Whisper model, local Ollama models, and the existing Piper voice model.

### Real microphone and speaker

One real default-input microphone capture of 3.063 s was made. The captured
WAV RMS was 0.021202 and peak amplitude was 0.186798. A real Piper
`speak()` call generated and played a short sentence in 3.366 s. This proves
the local capture/playback path, although an automated acoustic room/speaker
capture is not equivalent to a controlled studio microphone test.

For a controlled acoustic test, Piper played
“What is a semaphore in programming?” through the default speaker while the
default microphone captured approximately 8 seconds of scheduled audio. The
physical environment/transcript was not stable enough to be used as a
controllable spoken-utterance corpus: Whisper transcribed the resulting WAV as
“Thanks for watching!” rather than the Piper source phrase. It was nevertheless
used as the same real-audio input for the before/after pipeline comparison
below.

### Ollama cold and warm

The chat model was stopped, then one request was issued:

| State | Wall time | Ollama load time |
| --- | ---: | ---: |
| Cold chat model | 2.904 s | 2.323 s |
| Warm chat model | 0.338 s | 0.001 s |

The warm response benefited from Ollama prompt caching
(`prompt_eval_cached_count=29`). These are single-run measurements and should
not be treated as statistical estimates.

### Before/after end-to-end processing

The committed `8960e9b` implementation and the current worktree processed the
same `/tmp/jarvis-controlled-real.wav` recording. Both used the temporary
SQLite databases and real Whisper, Ollama, Piper synthesis, and speaker
playback. The recording's transcription was “Thanks for watching!”; the
utterance was not identical to the Piper source phrase and the source acoustic
environment was noisy, so this is a directional real-hardware comparison, not
a transcription-quality benchmark.

| Implementation | End-to-end processing |
| --- | ---: |
| Committed `8960e9b` | 39.779 s |
| Current worktree | 34.044 s |

Current run detail: 8.141 s Whisper transcription, 3.644 s Whisper model load,
6.101 s fact extraction, 12.144 s Ollama response generation, 3.919 s Piper/TTS
inclusive, and 3.040 s measured playback. The current run was 5.735 s faster
(14.4%) than the committed run. Ollama generated different responses in the two
runs, and this was not a controlled repeated trial, so it is not claimed as a
guaranteed end-to-end improvement.

## Hardware benchmark reproduction

1. Record a real microphone sample:

```bash
uv run python - <<'PY'
import sounddevice as sd
import soundfile as sf
audio = sd.rec(3 * 16000, samplerate=16000, channels=1, dtype='int16')
sd.wait()
sf.write('/tmp/jarvis-real-mic-check.wav', audio, 16000, subtype='PCM_16')
PY
```

2. Exercise real Piper playback:

```bash
uv run python - <<'PY'
from app.audio.text_to_speech import speak
speak('IRRU real speaker test.')
PY
```

3. Measure Ollama cold/warm state:

```bash
ollama stop qwen2.5:1.5b
time curl -sS -H 'Content-Type: application/json' \
  -d '{"model":"qwen2.5:1.5b","messages":[{"role":"user","content":"Reply with exactly: benchmark cold."}],"stream":false,"keep_alive":"5m","options":{"num_ctx":3072,"num_predict":32,"temperature":0.3}}' \
  http://127.0.0.1:11434/api/chat
time curl -sS -H 'Content-Type: application/json' \
  -d '{"model":"qwen2.5:1.5b","messages":[{"role":"user","content":"Reply with exactly: benchmark warm."}],"stream":false,"keep_alive":"5m","options":{"num_ctx":3072,"num_predict":32,"temperature":0.3}}' \
  http://127.0.0.1:11434/api/chat
```

For a same-input before/after run, archive the committed implementation to
a temporary directory, provide it the repository voice model, and run each
implementation with `record_audio` redirected to the exact same WAV and a
temporary SQLite database. Run each implementation multiple times and compare
medians where repeatability is important.
