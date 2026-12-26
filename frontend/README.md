# IRRU Assistant Frontend

The frontend is a Next.js App Router application using TypeScript and Tailwind
CSS. It talks directly to the local FastAPI service through a typed API client;
conversation state and message history are loaded from the backend rather than
mocked in the browser.

## Requirements

- Node.js 20.9 or newer
- npm
- Python 3.13+
- `uv`

## Configuration

Copy `.env.example` to `.env.local` and set the backend URL:

```dotenv
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
```

This value is public frontend configuration, not a secret. The backend permits
development requests from `http://localhost:3000` and
`http://127.0.0.1:3000`.

## Run locally

From the repository root, install/start the backend:

```bash
uv sync
uv run uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal, install and start the frontend:

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Open <http://localhost:3000>. The backend health endpoint is
<http://127.0.0.1:8000/health>.

## Development checks

Run these from `frontend/`:

```bash
npm run lint
npm run typecheck
npm run build
```

The project does not currently define a frontend test runner.

## API integration

`src/lib/api.ts` owns the API base URL, request/response types, pagination,
network error reporting, and HTTP error handling. The interactive workspace
uses it for:

- `GET /health`
- `GET` and `POST /api/v1/conversations`
- `GET`, `PATCH`, and `DELETE /api/v1/conversations/{conversation_id}`
- `GET` and `POST /api/v1/conversations/{conversation_id}/messages`

The message POST is the backend's conversation-aware chat operation: it stores
the user message, runs the existing assistant pipeline, stores the assistant
reply, and returns both message IDs. The UI reloads the persisted messages
after a successful response. Requests are scoped to the selected conversation;
stale message loads are ignored after switching sessions.

The frontend includes browser microphone capture and sends 16 kHz WAV audio to
the conversation voice endpoint. The existing Python `voice_main.py` terminal
assistant remains available and continues using its active conversation.

Wake-word detection is not implemented. "irru" is the intended project wake
phrase for a future feature; selecting/starting voice capture is currently
explicit and does not listen always-on.
