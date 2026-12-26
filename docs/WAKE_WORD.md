# IRRU wake-word setup

## Engine selection

IRRU uses openWakeWord with an explicit custom model. openWakeWord is Apache
2.0, offline, CPU-oriented, and installable with Python 3.13 in this project.
It is a real keyword-spotting engine, not Whisper string matching.

No verified pretrained `irru` model is bundled or known to exist. The runtime
refuses to start wake listening unless `IRRU_WAKE_WORD_MODEL_PATH` points to a
real model file. It does not synthesize or substitute a fake model.

Porcupine is an alternative with Python 3.13 support, but custom keywords
require Picovoice Console/custom model creation and an AccessKey, and are not
used in this implementation.

## Acquire or train the model

Use openWakeWord's official model-training assets:

- Repository: <https://github.com/dscripka/openWakeWord>
- Training notebook:
  <https://github.com/dscripka/openWakeWord/blob/main/notebooks/training_models.ipynb>
- Automatic training notebook:
  <https://github.com/dscripka/openWakeWord/blob/main/notebooks/automatic_model_training.ipynb>
- Repository license: Apache-2.0

The training procedure must produce a keyword model configured for **irru**
and export a model usable by openWakeWord. Follow the official notebooks,
collect sufficient positive recordings of `irru` from multiple speakers and
devices, and include negative/similar-word/background data. Validate the
resulting model on held-out recordings and actual hardware before enabling it.

Do not copy the generated model into the repository unless its license/source
and distribution permissions are verified. Model files should normally be kept
out of Git.

## Configuration

```dotenv
IRRU_WAKE_WORD_ENABLED=true
IRRU_WAKE_WORD=irru
IRRU_WAKE_WORD_THRESHOLD=0.5
IRRU_WAKE_WORD_COOLDOWN_SECONDS=2.0
IRRU_WAKE_WORD_MODEL_PATH=/absolute/path/to/irru.onnx
IRRU_WAKE_WORD_DEVICE=cpu
```

Threshold and cooldown require hardware tuning. Start with the documented
defaults, then measure false positives and false negatives. CPU is the only
supported device in this integration.

Set `IRRU_WAKE_WORD_ENABLED=false` to preserve the existing keyboard/manual
voice workflow.

## Run

```bash
uv sync
uv run python voice_main.py
```

With a valid model, startup reports that IRRU is listening. Detection closes
the wake listener's microphone stream, command capture starts, and listening
returns after the response pipeline. Without a model or with a model-loading
failure, startup reports the blocker and falls back to manual voice mode.

No wake-word detection or microphone accuracy should be considered complete
until a real `irru` model loads and actual microphone detections are observed.

## Ubuntu microphone setup

```bash
pactl list short sources
uv run python -c "import sounddevice as sd; print(sd.query_devices())"
```

Select the desired source in PulseAudio/PipeWire and test room silence, clear
`irru` utterances, similar words, distances, noise, repeated phrases, immediate
command speech, and accidental activation by Piper output.
