# Personal AI Assistant — Project State

## Natural-language task management

IRRU routes supported task requests through the existing task tool registry and
SQLite task CRUD implementation. Supported examples include creating,
listing/filtering, completing, updating, and explicitly confirmed deletion.
Ambiguous task references and ambiguous relative deadlines request
clarification. The frontend includes task-panel filters, creation, inline
editing, completion, deadline clearing, and confirmed deletion.

### Task deadlines

- Natural-language relative deadlines include today, tomorrow, day-after-
  tomorrow, relative days/hours, and next weekdays.
- Named absolute dates and explicit ISO 8601 datetimes are supported.
- The configured `IRRU_TIMEZONE` (default `Asia/Kathmandu`) is used for
  interpreting local deadlines.
- Stored task deadlines are timezone-aware UTC timestamps. Frontend
  `datetime-local` editing uses the backend-configured IRRU timezone rather
  than the browser timezone and converts wall-clock values to UTC for storage.
- Unsupported formats, missing values, ambiguous numeric dates/weekdays,
  invalid calendar dates and past deadlines receive clarification instead of
  silently inventing a deadline.
- February 29 without a year resolves to the next valid future leap day;
  explicit non-leap years remain invalid.

Last updated: 2026-12-26

## Persistent reminders — Milestone 2

IRRU stores reminders separately from tasks in a SQLite `reminders` table.
Reminder deadlines are timezone-aware UTC values and statuses are `pending`,
`delivered`, or `cancelled`. Delivery claims use a SQLite `BEGIN IMMEDIATE`
transaction and are idempotent; concurrent/duplicate requests cannot normally
change a pending reminder into more than one delivered record.

API endpoints:

- `POST /api/v1/reminders` — create
- `GET /api/v1/reminders` — list, optionally by status
- `GET /api/v1/reminders/due` — retrieve due pending reminders
- `GET /api/v1/reminders/{id}` — retrieve
- `PATCH /api/v1/reminders/{id}` — update
- `POST /api/v1/reminders/{id}/cancel` — cancel
- `POST /api/v1/reminders/{id}/delivered` — atomically claim delivery
- `POST /api/v1/reminders/{id}/claim` — atomically claim and report whether
  this caller made the new claim
- `POST /api/v1/reminders/{id}/retry` — restore a matching failed claim to
  pending

The frontend reminder panel supports create/edit/cancel and upcoming, due,
and delivered views. It requests browser notification permission explicitly
and polls due reminders while the application is open (currently 30 seconds).
Browser notifications cannot be delivered while the frontend is closed.

### Milestone 2.1.1 crash-safe delivery leases

Reminder delivery uses a temporary SQLite-backed lease (default 120 seconds,
configurable with `IRRU_REMINDER_LEASE_SECONDS`). Claim acquisition stores an
unpredictable token, claim timestamp, and UTC lease-expiration timestamp.
Public reminder statuses remain `pending`, `delivered`, and `cancelled`.

- Due reminder retrieval includes pending reminders with no active lease or an
  expired lease, and excludes active leased reminders.
- Claiming is atomic and enforces cancellation, delivered status, active leases,
  and expiry takeover.
- Finalization requires a matching token and unexpired lease.
- Notification-construction failure releases only the matching token-owned
  lease, leaving the reminder pending.
- Expired abandoned claims are recovered by normal polling; no background
  scheduler is required.
- The legacy timestamp retry endpoint is disabled (410); use token-owned
  finalization/release endpoints.

API additions:

- `POST /api/v1/reminders/{id}/claim`
- `POST /api/v1/reminders/{id}/finalize`
- `POST /api/v1/reminders/{id}/release`

This provides at-least-once browser delivery. A browser crash after notification
construction but before finalization can produce a duplicate notification after
lease expiry. Notification construction does not guarantee that the user saw or
acknowledged the notification.

### Optional service-worker delivery

IRRU registers a best-effort reminder service worker and stores the configured
API base locally in the worker cache.

- **Page-open polling:** the Next.js page polls every 30 seconds while open.
- **Optional service-worker execution:** a worker can poll while the page is
  closed if the browser process remains eligible and running.
- **Periodic Background Sync:** feature-detected and optional; browsers may
  deny registration or scheduling, and intervals are not guaranteed.
- **Ordinary Background Sync:** registered with feature detection when
  `registration.sync` is available. Support and scheduling are browser and OS
  dependent and not guaranteed.

The installed worker caches the app shell and Next.js static assets for
best-effort offline interface loading. API data is not guaranteed offline;
mutating actions require connectivity, and the UI shows an offline status.

The worker uses the same SQLite lease/claim/finalize/release API as the page.

This removes the page-open-only limitation for browsers that keep a service
worker eligible and running, but cannot guarantee delivery: a fully closed
browser process, stopped OS, unsupported/disabled worker APIs, or blocked
background activity may prevent execution. A browser Notification API still
cannot report that the user saw or acknowledged a notification. At-least-once
duplicate possibilities remain after crashes between notification construction
and backend finalization.
Duplicate frontend refreshes/tabs are additionally guarded with local storage,
while backend delivery remains the authoritative idempotent claim.

No reminders are mixed with task deadlines, and no recurring reminders,
Redis, Celery, or cloud services are used.

## Desktop interaction — Wayland milestone

IRRU desktop control uses a modular backend interface. The current Linux
GNOME/Wayland implementation uses `ydotool`/uinput and requires:

- Ubuntu `ydotool` package;
- `/dev/uinput` access (normally membership in the `input` group);
- a running `ydotoold` daemon and accessible socket;
- a desktop session restart/login after group changes.

Desktop tools are narrowly allowlisted and bounded. No shell execution is
used. `stop_desktop_control` and `release_all_inputs` attempt to release held
inputs.

Permission-authorized screenshots use XDG Desktop Portal Screenshot.
Temporary copies are used for local OCR with Tesseract; portal-created source
screenshots are removed when IRRU recognizes its generated `Pictures`
Screenshot filename. OCR visual grounding supports locating unambiguous visible
text and a confirmed grounded-click tool.

XDG Desktop Portal RemoteDesktop session creation is not functional in the
installed GNOME portal in this environment (`CreateSession` disconnects the
portal request without replying). Portal-backed input is therefore not claimed
as working; current real input remains the uinput/ydotool backend and requires
manual session/permission verification.

Manual verification is required after a login/session restart:

1. Confirm `groups | grep input`.
2. Start/enable `ydotoold` for the user session.
3. Confirm `ydotool debug` succeeds with the daemon socket.
4. Call `get_desktop_capabilities`.
5. Test a relative move, bounded click/key, and stop in a safe area.
6. Do not test typing into password fields.

This pass does not claim portal capture or GNOME visual grounding works.

### Milestone 2.1 delivery reliability

Notification permission is not requested repeatedly; denied/default/
unsupported states are shown in the reminder panel. Reminders are not claimed
unless notification permission is granted and the browser API is available.
An atomic claim distinguishes a new claim from an already-delivered reminder.
If notification construction fails after a claim, the matching claim is reset
to pending for retry. The existing SQLite statuses remain
`pending/delivered/cancelled`; separate failed/claimed states are unnecessary
because claim identity is returned atomically and retry uses the claim
timestamp.

Browser tabs coordinate with Web Locks when available. Broadcast/local-storage
coordination is a fallback, not the sole safety mechanism. Backend claim
idempotency remains authoritative. Clearing `due_at` is unsupported and the
frontend prevents sending null.

Browser notifications cannot be delivered while the frontend is closed.

## Milestone 2.2 — Daily planning and morning briefing

IRRU includes a read-only planning aggregation service under `app/planning/`.
It combines existing task and reminder records without duplicating them:

- overdue, today's, and seven-day upcoming tasks;
- tasks without deadlines;
- tasks completed on the selected local day;
- pending reminders due today/upcoming;
- deterministic top recommendations.

The configured `IRRU_TIMEZONE` (default `Asia/Kathmandu`) defines local day
boundaries. UTC timestamps are converted before day classification, and aware
timezone boundaries are used so DST transitions are handled by `zoneinfo`.
The planner supports an optional strict `YYYY-MM-DD` date query.

API:

- `GET /api/v1/planning/briefing`
- `GET /api/v1/planning/briefing?date=YYYY-MM-DD`

Natural-language tool `daily_briefing` supports requests including:

- "What should I focus on today?"
- "Give me my daily briefing."
- "What are my priorities today?"
- "Show my overdue tasks."
- "What do I have scheduled for tomorrow?"
- "Summarize my progress today."

Priority recommendations are deterministic from overdue status, deadline
proximity, priority, and task status. The LLM may phrase results but cannot
invent or overwrite task/reminder records.

Known limitations:

- The briefing is a point-in-time snapshot and is not an automatic scheduler.
- "Upcoming" tasks/reminders uses the next seven local calendar days after the
  selected day.
- Recommendations are intentionally simple and explainable, not learned ML
  predictions.
- DST-aware zone boundaries are calculated, but unusual timezone/date
  transitions or nonexistent local instants remain subject to Python timezone
  behavior.

  For today's briefing, overdue is strictly `due_at < injected/current UTC now`;
  tasks due exactly at now remain due today. For an explicitly requested
  historical or future date, overdue means deadlines before that local day's
  start; the selected date is not mixed with the current-time cutoff.

## Project goal

Build IRRU, a local-first personal AI assistant, from production-ready
components with persistent memory and voice interaction.

The assistant should support voice interaction, local LLM responses, persistent personal memory, tool execution, and eventually more advanced agentic workflows.

## Development environment

- OS: Ubuntu 26.04.1 LTS
- Python: 3.13
- Dependency manager: uv
- LLM runtime: Ollama
- LLM: qwen2.5:1.5b
- Embeddings: nomic-embed-text
- Speech-to-text: faster-whisper, Medium model, CPU int8
- Text-to-speech: piper-tts 1.9.2
- TTS voice: en_US-lessac-medium
- Hardware: Intel i5-1235U, CPU inference

## Implemented architecture

### Voice pipeline
- Microphone audio recording
- Whisper speech-to-text
- Intent and request routing
- Tool execution or LLM response
- Persistent conversation storage
- Piper speech generation
- Speaker playback

### Memory
- SQLite-based persistent conversations
- Embedding-based memory retrieval
- Personal fact storage
- Automatic fact extraction using LLM and deterministic Python rules
- Source message IDs associated with saved facts
- Semantic retrieval of historical user-assistant conversation pairs
- Current-message exclusion during historical retrieval
- Cosine similarity validation and relevance ranking
- Recent duplicate conversation filtering

### Request routing
- Personal memory retrieval
- Unknown personal information handling
- General LLM responses
- Calculator tool routing
- Date/time tool routing
- Incomplete calculation detection

### Tools
- Calculator
- Current date/time
- Tool registry and dispatcher
- Input validation and error handling

## Important implementation details

- `app/audio/speech_to_text.py`: Whisper transcription.
- `app/audio/text_to_speech.py`: Piper speech generation and audio playback.
- `app/tools/intent_router.py`: Intent detection and incomplete calculation detection.
- `app/tools/calculator.py`: Safe calculator implementation.
- `app/tools/dispatcher.py`: Tool dispatching.
- `app/tools/registry.py`: Available tool registration and execution.
- `app/response_router.py`: Coordinates memory, tools, and LLM responses.
- `app/memory_retriever.py`: Retrieves relevant personal and general knowledge.
- `app/llm.py`: Local LLM integration.
- `app/memory.py`: Persistent memory and semantic conversation retrieval.
- `tests/test_conversation_memory.py`: Conversation retrieval tests.
- `tests/test_llm.py`: LLM context serialization and security-rule tests.

Verify actual local files before making architectural changes.

## Verified status — 2026-12-25

- Calculator tests pass.
- Intent router tests pass.
- Memory retriever tests pass.
- Response router tests pass.
- Tool dispatcher tests pass.
- Tool registry tests pass.
- Incomplete calculations are intercepted before tool execution or LLM fallback.
- Compound incomplete expressions are detected.
- Piper import migrated to `from piper_tts import PiperVoice`.
- Piper import verified with DeprecationWarning treated as an error.
- Full test suite: 118 passed.
- Historical conversation pairs are retrieved using semantic similarity.
- Current user messages are excluded from historical retrieval.
- Personal facts and historical conversations are serialized as structured JSON.
- Memory security rules distinguish historical messages from the active user request.
- Tests verify that malicious historical content is serialized as data.
- LLM tests: 8 passed.
- Git whitespace validation: `git diff --check` passed.
- One successful live voice interaction verified:
  "Calculate 125 multiplied by 8" → calculator result 1000 → spoken response.

The successful voice interaction is one verified sample, not proof of robust voice recognition in every situation.

## Known limitations and future work

- Improve speech recognition and recording behavior.
- Add stronger conversation follow-up context.
- Improve memory retrieval, updates, and conflict handling.
- Add more useful tools with strict permissions.
- Add planning and multi-step agent execution.
- Add logging, observability, and evaluation.
- Improve error recovery and production reliability.
- Add a user interface and packaging.
- Evaluate optional NVIDIA GPU acceleration when suitable hardware is available.

## Development rules

1. Work incrementally.
2. Write tests before or alongside behavior changes.
3. Run offline tests before expensive live voice tests.
4. Do not rerun the voice assistant after every code change.
5. Investigate root causes before applying patches.
6. Preserve existing working functionality.
7. Give exact Ubuntu commands and complete code changes.
8. Verify results before marking a feature complete.
9. Update this file after meaningful architectural or milestone changes.

## Current position

The core voice, memory, routing, and basic tool-execution pipeline exists.

The latest verified milestone is 118 passing tests, including semantic conversation retrieval and LLM context-security tests.

Next development phase: evaluate memory retrieval quality, context relevance, and actual local-model prompt-injection resistance before expanding tool capabilities.
