# Personal AI Assistant — Copilot Implementation Brief

## 1. Project mission

Build a production-ready, local-first personal AI assistant (Jarvis).

The existing assistant already has a working Python core:
- FastAPI backend
- SQLite persistent memory
- Ollama local LLM
- Semantic embeddings and retrieval
- Personal fact extraction
- Task management
- Calculator and date/time tools
- Faster-Whisper speech-to-text
- Piper text-to-speech
- Voice interaction pipeline

Do not rewrite the existing assistant. Extend it safely.

## 2. Development environment

- OS: Ubuntu 26.04.1 LTS
- Python: 3.13+
- Dependency manager: uv
- Backend: FastAPI
- Database: SQLite
- Frontend target: Next.js + TypeScript
- Styling target: Tailwind CSS + shadcn/ui
- Local LLM: Ollama
- Embeddings: nomic-embed-text
- Speech recognition: Faster-Whisper
- Speech generation: Piper

Keep the architecture local-first and suitable for a CPU-only laptop.

## 3. Mandatory engineering rules

1. Inspect the repository before editing anything.
2. Read the existing implementation and tests.
3. Never assume documentation is more current than the code.
4. Do not rewrite working modules unnecessarily.
5. Do not introduce microservices.
6. Do not introduce Redis, Celery, PostgreSQL, or cloud services without a demonstrated requirement.
7. Preserve existing public interfaces unless a migration is planned and tested.
8. Write tests before or alongside implementation.
9. Keep SQLite migrations transactional, repeatable, and data-preserving.
10. Never delete, reset, or overwrite the user's real database.
11. Never commit database files, backups, model files, secrets, or .env files.
12. Do not make network services publicly accessible by default.
13. Do not claim a feature works unless tests or an explicit verification prove it.
14. Work in small milestones. Do not implement the entire roadmap in one pass.
15. Explain changed files, design decisions, risks, and commands to verify.

## 4. Current architecture to preserve

Important existing files:

- app/memory.py
- app/assistant.py
- app/response_router.py
- app/memory_extractor.py
- app/memory_retriever.py
- app/embeddings.py
- app/tasks.py
- app/llm.py
- app/tools/
- backend/app/main.py
- backend/app/services/chat.py
- backend/app/schemas/chat.py
- tests/
- backend/tests/

The existing task manager shares the SQLite connection infrastructure from app.memory.
Do not break task CRUD while changing the memory schema.

The existing voice assistant must continue to work during backend changes.

## 5. Current milestone — Conversation session architecture

This is the ONLY implementation milestone to start with.

### Problem

The current `conversations` table stores individual messages:
- id
- role
- content
- created_at

It does not represent separate chat sessions.

The API currently exposes a basic POST `/api/v1/chat` endpoint and retrieves global recent history.

This prevents the frontend from reliably supporting multiple independent conversations.

### Target logical schema

Separate chat sessions from messages.

`conversations`:
- id
- title
- created_at
- updated_at

`messages`:
- id
- conversation_id (foreign key to conversations.id)
- role
- content
- created_at

`embeddings`:
- id
- message_id (foreign key to messages.id)
- vector
- model
- created_at

`facts`:
- id
- category
- fact_key
- fact_value
- source_message_id (foreign key to messages.id, nullable)
- updated_at

Preserve all historical message IDs, embedding IDs, fact IDs, timestamps, vectors, and values.

Historical messages must be assigned to one imported/default conversation.
Do not lose message order or break fact references.

### Migration requirements

Before implementing the migration:

1. Inspect the exact existing SQLite schema.
2. Inspect all existing tests and task-table dependencies.
3. Design a migration that handles:
   - A fresh database.
   - The current legacy database.
   - An already-migrated database.
4. Use temporary SQLite databases in tests.
5. Preserve existing IDs and foreign-key relationships.
6. Verify `PRAGMA foreign_key_check`.
7. Verify `PRAGMA integrity_check`.
8. Verify the migration is idempotent.
9. Verify an existing tasks table survives unchanged.
10. Test rollback behavior on migration failure.

Do not run migration against the user's real database during development.
Do not use destructive table drops as a shortcut.

### Memory API requirements

Update memory operations to support session IDs:

- Create a conversation.
- List conversations.
- Retrieve one conversation.
- Rename a conversation.
- Delete a conversation safely.
- Save a message to a specific conversation.
- Retrieve recent messages from a specific conversation.
- Count messages.
- Search semantic conversation history.
- Pair user messages with assistant replies only within the same conversation.

Define and document a backward-compatible default conversation for existing voice and legacy API callers.

Do not silently create a new conversation on every voice turn.

### FastAPI requirements

Keep existing `/api/v1/chat` working as a backward-compatible endpoint.

Add session-aware endpoints:

- POST `/api/v1/conversations`
- GET `/api/v1/conversations`
- GET `/api/v1/conversations/{conversation_id}`
- PATCH `/api/v1/conversations/{conversation_id}`
- DELETE `/api/v1/conversations/{conversation_id}`
- GET `/api/v1/conversations/{conversation_id}/messages`
- POST `/api/v1/conversations/{conversation_id}/messages`

Use Pydantic request and response schemas.
Validate IDs and input lengths.
Return 404 for unknown conversations.
Do not expose internal exceptions or database details to API clients.

The session-aware chat endpoint must:
1. Validate the conversation.
2. Load history only from that conversation.
3. Save the user message in that conversation.
4. Run the existing fact extraction and response router.
5. Save the assistant response in the same conversation.
6. Return message IDs and conversation ID.

Avoid duplicating the assistant's core processing logic.

## 6. Test requirements

Add or update tests for:

- Fresh schema initialization.
- Legacy schema migration.
- Migration idempotency.
- Data and ID preservation.
- Embedding foreign keys.
- Fact source references.
- Task table preservation.
- Foreign-key integrity.
- Conversation CRUD.
- Message CRUD.
- Session-isolated recent history.
- Session-isolated user/assistant pairing.
- Invalid conversation IDs.
- API validation and error responses.
- Backward compatibility of `/api/v1/chat`.
- Existing voice assistant compatibility.

Run:

`uv run pytest -q`

Also run:

`git diff --check`

Do not reduce or remove existing test coverage to make tests pass.

## 7. Implementation sequence

Work in this order:

Milestone A:
- Inspect current implementation and tests.
- Write migration tests.
- Implement safe schema migration.
- Verify with temporary SQLite databases.

Milestone B:
- Update memory functions.
- Update semantic retrieval.
- Preserve default conversation behavior.
- Run memory and task tests.

Milestone C:
- Add conversation service and Pydantic schemas.
- Add FastAPI endpoints.
- Update API tests.
- Verify backward compatibility.

Milestone D:
- Run the complete test suite.
- Review database migration safety.
- Update docs/PROJECT_STATE.md.
- Document API endpoints and example requests.

STOP after Milestone D.
Do not start frontend implementation yet.

## 8. Future roadmap (do not implement now)

After the backend milestone is verified:

Frontend:
- Next.js + TypeScript
- Tailwind CSS + shadcn/ui
- Chat interface
- Conversation sidebar
- Message history
- Task and reminder dashboard
- Memory management
- Assistant status and settings
- Responsive desktop/mobile UI
- Voice interaction controls

Voice improvement:
- Better recording lifecycle
- Streaming or low-latency transcription where practical
- Natural TTS playback
- Interruption handling
- Wake-word detection
- Noise handling
- Shared text/voice conversation context

Advanced agent:
- Permission-controlled tool execution
- Planning and multi-step workflows
- Proactive reminders
- Audit logs
- Observability
- Evaluation and reliability tests

## 9. Copilot response format

Before editing:
- Summarize the current architecture.
- Identify affected files.
- Explain migration risks.
- Propose the test plan.

After each milestone:
- List files changed.
- Explain implementation decisions.
- Show tests executed and exact results.
- Identify unresolved risks.
- Provide the next command to run.

Do not claim completion if tests were not executed.

Start now with Milestone A only.
