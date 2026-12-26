# IRRU Personal AI Assistant

IRRU is a local-first personal AI assistant for FastAPI text/voice chat,
conversation-aware SQLite memory, local Ollama responses, Faster-Whisper
transcription, and Piper text-to-speech.

The intended wake phrase is `irru`. Wake-word detection is not implemented in
this repository phase: voice capture is started explicitly by the terminal or
frontend, and the assistant does not listen always-on.

## Architecture

- Python 3.13 monolith: voice pipeline, memory, tools, and Ollama integration
- FastAPI backend: text and conversation voice endpoints
- SQLite: conversations, messages, embeddings, and facts
- Next.js frontend: conversation and browser voice interface
- Faster-Whisper: local CPU speech-to-text
- Piper: local text-to-speech
- Ollama: local chat and embedding models

## Installation

```bash
uv sync
cd frontend
npm install
```

Copy environment templates without committing secrets:

```bash
cp .env.example .env
cd frontend
cp .env.example .env.local
```

## Run IRRU

Backend:

```bash
uv run uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal voice assistant:

```bash
uv run python voice_main.py
```

Frontend:

```bash
cd frontend
npm run dev
```

Open <http://localhost:3000>. Press Enter in the terminal voice assistant to
start listening, or use the frontend Voice control.

## Voice assistant

Smart 16 kHz mono capture uses WebRTC VAD and trailing silence. Fixed-duration
capture remains available with `AUDIO_VAD_ENABLED=false`. See
[SMART_AUDIO_CAPTURE.md](docs/SMART_AUDIO_CAPTURE.md) and
[VOICE_PERFORMANCE.md](docs/VOICE_PERFORMANCE.md).

Terminal conversation commands include `:help`, `:list`, `:new [title]`,
`:use <id>`, `:rename <id> <title>`, and `:delete <id>`. `q` or `quit` exits.

## Configuration

Audio settings are documented in [.env.example](.env.example). Existing
`jarvis_*` temporary/database/path identifiers are internal compatibility names
and are not the assistant's visible identity.
