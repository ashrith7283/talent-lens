# Talent Lens — Full System Architecture

> Feed this document into Claude to generate a colorful architecture diagram.
> Color key suggestion: **Blue** = Frontend (Angular), **Green** = Backend (FastAPI), **Orange** = AI/LLM layer, **Purple** = External APIs, **Red** = Real-time transport layer.

---

## System Overview

Talent Lens is an AI-powered technical interview platform. The browser captures camera + microphone via WebRTC, streams audio to a Python backend, which transcribes speech, evaluates answers with a multi-agent OpenAI system, and replies with TTS audio over WebSocket.

---

## Monorepo Structure

```
talent-lens/
├── talent-lens-api/     ← FastAPI Python backend (port 8001)
│   ├── main.py
│   ├── routes/
│   │   ├── webrtc.py
│   │   └── websocket.py
│   ├── controllers/
│   │   └── interview_controller.py
│   └── services/
│       ├── interview_service.py
│       ├── transcription_service.py
│       └── session_manager.py
└── talent-lens-web/     ← Angular 21 frontend (port 4200)
    └── src/app/
        ├── core/services/core.ts
        ├── core/services/firebase.ts
        └── core/components/home/home.ts
```

---

## Layer 1 — Frontend (Angular 21) [COLOR: Blue]

### `home.ts` — Primary Interview UI Component
- Standalone Angular component using **Angular Signals** for reactive state
- Captures camera + microphone via `navigator.mediaDevices.getUserMedia`
  - Audio constraints: 16kHz, mono, `echoCancellation: true`, `noiseSuppression: true`, `autoGainControl: true`
- Renders: animated AI orb, user camera feed, transcript display, evaluation badges, post-interview report
- State signals: `interviewActive`, `isAiSpeaking`, `currentQuestion` (of 3), `aiMessage`, `userTranscript`, `interviewReport`
- UI library: **PrimeNG** (Aura theme) — ButtonModule, CardModule, TagModule, BadgeModule
- On `startInterview()`:
  1. Calls `core.prewarmAudio()` — initializes AudioContext at 24kHz during user gesture
  2. Calls `core.createPeerConnection(stream)` — WebRTC SDP exchange
  3. Calls `core.waitForWebSocket()` — polls until WS is open (3s timeout, 20ms interval)
  4. Calls `core.startInterview()` — sends `{type: "start_interview"}` over WebSocket

### `core.ts` — Orchestration Service
- Manages `RTCPeerConnection` (STUN: `stun.l.google.com:19302`) and `WebSocket`
- Waits for full ICE gathering before sending offer to backend
- Exposes `messages$` (Subject) and `isAiSpeaking$` (Subject) observables
- Audio playback pipeline: base64 PCM → `Uint8Array` → `Int16Array` → `Float32Array` → `AudioBufferSourceNode`
- **Echo prevention**: mutes mic track (`track.enabled = false`) before playing AI audio; unmutes + 150ms delay after
- `prewarmAudio()` — creates `AudioContext({sampleRate: 24000})` on user gesture to avoid browser autoplay suspension

### `firebase.ts` — Firebase Integration
- Firebase Hosting deployment (project: `talent-lens-c10af`)

---

## Layer 2 — Backend Entry Point (FastAPI) [COLOR: Green]

### `main.py`
- FastAPI app, title: "Talent Lens API v1.0.0", port 8001
- CORS: `allow_origins=["*"]`, `allow_methods=["*"]`, `allow_headers=["*"]`
- Registers two routers: `webrtc_router`, `websocket_router`
- `GET /` — health check: `{"status": "ok"}`
- `startup` event logs: "Talent Lens API started successfully"

---

## Layer 3 — Routes [COLOR: Green]

### `routes/webrtc.py`
- **`POST /offer`** — receives `{sdp, type, sessionId}` (Pydantic `Offer` model)
  - Creates `RTCPeerConnection`
  - Calls `session_manager.create_session(session_id, pc)` → returns `InterviewController`
  - Registers `@pc.on("track")` → on audio track: fires `asyncio.ensure_future(controller.transcription_service.start_transcription(track))`
  - Registers `@pc.on("connectionstatechange")` → on `failed`/`closed`: calls `session_manager.cleanup_session()`
  - Adds silent `AudioStreamTrack` placeholder to peer connection
  - Returns `{sdp: answer.sdp, type: answer.type}`
- **`POST /end-interview`** — receives `{sessionId}`, calls `session_manager.cleanup_session()`

### `routes/websocket.py`
- **`WS /ws/{session_id}`** — accepts WebSocket, registers it via `session_manager.add_websocket()`
- Waits for JSON messages in a loop
- On `{type: "start_interview"}` → calls `controller.start_interview()`
- On disconnect: `session_manager.remove_websocket()`

---

## Layer 4 — Controller [COLOR: Green]

### `controllers/interview_controller.py` — `InterviewController`
The central orchestrator for a single interview session.

**State flags:**
- `is_ai_speaking` — true while TTS audio is being sent/played
- `speech_cooldown` — brief flag after AI finishes (avoids echo capture)
- `silence_timeout_seconds = 1.2` — silence threshold before triggering transcription
- `_no_response_attempts` — counter for consecutive empty transcriptions (max: 3 → auto-advance)

**Flow:**
1. `start_interview()` → calls `interview.get_next_question(is_first=True)` → calls `speak()`
2. `speak(text)`:
   - Sets `is_ai_speaking = True`, clears audio buffer
   - Calls `interview.generate_speech(text)` if no pre-generated audio
   - Sends `{type:"audio", text, audio:<base64 PCM>, format:"pcm", sampleRate:24000, channels:1}` over WebSocket
   - Waits `audio_duration + 0.2s` for playback
   - Clears buffer again, waits 0.2s cooldown, starts silence timeout timer
3. **Silence timeout** (`_silence_timeout`): after 1.2s of silence → calls `transcription_service.transcribe_buffered()`
   - If transcript found: calls `on_user_speech(transcript)`
   - If empty: increments `_no_response_attempts`; after 3 attempts, injects `"I don't have an answer for this one."` and moves on
4. `on_user_speech(transcript)`:
   - Sends `{type:"transcript", text, speaker:"user"}` to frontend
   - Determines if this is the last question (`question_count + 1 >= max_questions`)
   - **Non-last question**: runs `asyncio.gather(evaluate_answer, get_next_question + generate_speech)` in parallel
   - **Last question**: only `evaluate_answer()`
   - On `InputGuardrailTripwireTriggered`: speaks "I noticed that response doesn't seem related to Angular..." and returns
   - Sends `{type:"evaluation", text, score, feedback}` to frontend
   - On last question: calls `generate_report()`, sends `{type:"report", ...}`, speaks `report.spoken_feedback`, sends `{type:"complete"}`
   - On non-last: calls `speak(next_question, audio_data=next_audio)` with pre-generated audio

**`AudioStreamTrack`** — `MediaStreamTrack` subclass that emits silent 10ms frames at 48kHz (placeholder; real AI audio goes over WebSocket)

---

## Layer 5 — Services [COLOR: Green]

### `services/session_manager.py` — `SessionManager` (singleton)
Global in-memory store (use Redis in production):
- `pcs: dict[str, RTCPeerConnection]`
- `websockets: dict[str, WebSocket]`
- `controllers: dict[str, InterviewController]`

Methods: `create_session()`, `add_websocket()`, `remove_websocket()`, `get_controller()`, `cleanup_session()` (closes PC, deletes all refs, calls `remove_session()` from interview_service)

### `services/transcription_service.py` — `TranscriptionService`
Handles raw WebRTC audio → text:
- **Audio pipeline**: WebRTC frames → `av.AudioResampler` → 16kHz mono s16 PCM → buffer
- **RMS VAD**: every frame, calculates `sqrt(mean(samples²))`; if RMS > 500 → calls `on_speech_activity()` (resets silence timer)
- **Batch transcription** (`transcribe_buffered()`):
  - Rejects audio < 0.5s
  - Wraps PCM in WAV header (RIFF/WAVE, 16kHz, 16-bit, mono)
  - Sends to **Deepgram Nova-2** prerecorded API: `model=nova-2`, `language=en-US`, `smart_format=True`, `punctuate=True`
  - Filters non-English: rejects non-Latin scripts (Cyrillic, Arabic, Hindi, CJK, Korean); requires ≥80% Latin letters
- `clear_buffer()` — discards buffered audio while AI is speaking (echo prevention)

### `services/interview_service.py` — `InterviewState` + Agents
Per-session interview state and the multi-agent AI system.

---

## Layer 6 — Multi-Agent AI System (openai-agents SDK) [COLOR: Orange]

### Main Agents

| Agent | Model | Role |
|---|---|---|
| `interviewer_agent` | **gpt-4o-mini** | Greets candidate, asks one Angular question per turn, maintains conversation history, never repeats questions |
| `evaluator_agent` | **gpt-4o** | Scores answer 0–10, classifies Correct/Partially Correct/Incorrect, writes one-sentence feedback. Has `combined_input_guardrail` |
| `summary_agent` | **gpt-4o** | Generates `InterviewReport` from all Q&A pairs with scores |

### Guardrail Agents (gpt-4o-mini)

| Guardrail | Type | Model | Purpose |
|---|---|---|---|
| `_relevance_check_agent` | Input (part of combined) | gpt-4o-mini | Rejects off-topic (non-software) responses — output: `RelevanceCheck {is_relevant: bool}` |
| `_safety_check_agent` | Input (part of combined) | gpt-4o-mini | Rejects offensive/inappropriate content — output: `SafetyCheck {is_safe: bool}` |
| `_angular_output_check_agent` | Output | gpt-4o-mini | Ensures generated questions stay in Angular ecosystem — output: `AngularCheck {is_angular: bool}` |

**`combined_input_guardrail`** — runs relevance + safety checks in **parallel** via `asyncio.gather` to halve guardrail latency. Trips if either check fails. Attached to `evaluator_agent`.

### Pydantic Output Models

```python
class EvaluationResult(BaseModel):
    score: int                    # 0–10
    evaluation: Literal["Correct", "Partially Correct", "Incorrect"]
    feedback: str                 # one-sentence constructive feedback

class InterviewReport(BaseModel):
    overall_score: float          # average of all scores, out of 10
    strengths: list[str]          # 2–3 bullets of what candidate did well
    areas_to_improve: list[str]   # 2–3 bullets of improvement areas
    spoken_feedback: str          # TTS-friendly 3–4 sentence summary starting with "Here is your interview summary."
```

### `InterviewState` (per session)
- Picks random topics from 20 `ANGULAR_TOPICS` (shuffled, no repeats per session)
- Tracks: `qa_pairs`, `used_questions`, `used_topics`, `_interviewer_history` (for multi-turn context)
- `get_next_question()` — picks topic, builds message with used_questions list, runs `Runner.run(interviewer_agent)`
- `evaluate_answer()` — formats `"Question: ...\nAnswer: ..."`, runs `Runner.run(evaluator_agent)`; appends to `qa_pairs`
- `generate_report()` — formats all Q&A pairs as text, runs `Runner.run(summary_agent)`
- `generate_speech(text)` → **OpenAI TTS-1**, voice: `alloy`, format: `pcm` (raw 16-bit PCM, 24kHz mono)

**20 Angular Topics Pool:** Components & Templates, Dependency Injection, Routing & Navigation, Reactive Forms, Template-driven Forms, HTTP Client & Interceptors, RxJS & Observables, Signals & Reactivity, Change Detection & OnPush, Structural Directives, Attribute Directives, Custom Pipes, Angular Testing (Jasmine/Karma/Jest), Performance Optimization, SSR / Angular Universal, Standalone APIs & NgModules migration, NgRx State Management, Angular Security (XSS/CSRF/CSP), Lazy Loading & Code Splitting, Angular Animations

---

## Layer 7 — External APIs [COLOR: Purple]

| Service | Usage |
|---|---|
| **Deepgram Nova-2** | Batch (prerecorded) speech-to-text; 16kHz WAV input; `smart_format + punctuate` |
| **OpenAI GPT-4o** | `evaluator_agent`, `summary_agent` |
| **OpenAI GPT-4o-mini** | `interviewer_agent`, all 3 guardrail agents |
| **OpenAI TTS-1** | Text-to-speech; voice: `alloy`; output: raw PCM 24kHz mono |
| **Firebase Hosting** | Frontend deployment (project: `talent-lens-c10af`) |
| **Google STUN** | `stun:stun.l.google.com:19302` — WebRTC ICE negotiation |

---

## Request Flow (Full Sequence) [COLOR: Red for transport layer]

```
Browser (Angular)                   Backend (FastAPI :8001)              External APIs
       |                                      |                                |
  [User clicks Start]                         |                                |
       |── prewarmAudio() ─────────────────>  |  (AudioContext 24kHz ready)    |
       |                                      |                                |
       |── POST /offer                        |                                |
       |   {sdp, type, sessionId: uuid} ───>  |                                |
       |                                      |── create RTCPeerConnection      |
       |                                      |── create InterviewController    |
       |                                      |── register @on("track")         |
       |<── {sdp: answer, type: answer} ─────|                                |
       |                                      |                                |
       |── WS /ws/{sessionId} ─────────────> |                                |
       |── {type: "start_interview"} ───────> |                                |
       |                                      |── get_next_question()           |
       |                                      |                         ──────>| GPT-4o-mini (interviewer)
       |                                      |<─────────────────────────────  | Question text
       |                                      |── generate_speech(question)     |
       |                                      |                         ──────>| OpenAI TTS-1 (alloy, PCM)
       |                                      |<─────────────────────────────  | Raw PCM bytes
       |<── {type:"audio", base64 PCM} ──────|                                |
       |                                      |                                |
  [Mic muted during AI audio playback]        |                                |
  [AudioContext decodes PCM → speaker]        |                                |
  [Mic unmuted after +150ms]                  |                                |
       |                                      |                                |
       |── WebRTC audio frames (mic) ───────> |                                |
       |                                      |── av.AudioResampler → 16kHz    |
       |                                      |── RMS VAD (threshold 500)      |
       |                                      |── reset 1.2s silence timer     |
       |   [1.2s silence detected]            |                                |
       |                                      |── transcribe_buffered()         |
       |                                      |   build WAV header             |
       |                                      |                         ──────>| Deepgram Nova-2
       |                                      |<─────────────────────────────  | transcript text
       |<── {type:"transcript", speaker:user} |                                |
       |                                      |                                |
       |                                      |── asyncio.gather():             |
       |                                      |   ├─ evaluate_answer()          |
       |                                      |   │   combined_input_guardrail  |
       |                                      |   │   (relevance ∥ safety)     |
       |                                      |   │                     ──────>| GPT-4o-mini × 2 (parallel)
       |                                      |   │                     ──────>| GPT-4o (evaluator)
       |                                      |   └─ get_next_question()        |
       |                                      |       + generate_speech()      |
       |                                      |                         ──────>| GPT-4o-mini (interviewer)
       |                                      |                         ──────>| OpenAI TTS-1 (pre-generated)
       |                                      |<─────────────────────────────  |
       |<── {type:"evaluation", score, feedback}                               |
       |<── {type:"audio", base64 PCM} ──────|  (pre-generated, plays instantly)|
       |                                      |                                |
       |   ... (repeat for 3 questions) ...   |                                |
       |                                      |                                |
       |                                      |── generate_report()             |
       |                                      |                         ──────>| GPT-4o (summary)
       |<── {type:"report", overall_score,    |<─────────────────────────────  |
       |     strengths, areas_to_improve}     |                                |
       |<── {type:"audio", spoken_feedback}   |── generate_speech(spoken_feedback)|
       |<── {type:"complete"} ───────────────|                                |
       |                                      |                                |
       |── POST /end-interview ─────────────> |── cleanup_session()            |
       |   {sessionId}                        |   (close PC, del refs)         |
```

---

## WebSocket Message Protocol

### Server → Client

| Type | Fields | Description |
|---|---|---|
| `audio` | `text`, `audio` (base64 PCM), `format:"pcm"`, `sampleRate:24000`, `channels:1` | AI speech chunk |
| `transcript` | `text`, `speaker:"user"` | Transcribed user answer |
| `evaluation` | `text` (Correct/Partially Correct/Incorrect), `score` (0–10), `feedback` | Per-answer evaluation |
| `report` | `overall_score`, `strengths[]`, `areas_to_improve[]` | Post-interview report |
| `complete` | `message` | Interview finished signal |

### Client → Server

| Type | Description |
|---|---|
| `start_interview` | Begin interview (sent after WebSocket is confirmed open) |

---

## Echo Prevention Strategy

Two-layer echo prevention ensures AI audio is never transcribed as user input:

1. **Frontend**: `setMicrophoneMuted(true)` disables audio track before playing AI audio. Re-enables after playback + 150ms delay.
2. **Backend**: `is_ai_speaking` + `speech_cooldown` flags → `clear_buffer()` discards any WebRTC audio received while AI is speaking or in cooldown.

---

## Concurrency Model

- **asyncio.gather**: evaluation + next-question-fetch + TTS run in parallel for non-last questions → next question audio is ready before evaluation result is even sent to frontend.
- **combined_input_guardrail**: relevance and safety checks run in parallel (two gpt-4o-mini calls simultaneously) to halve guardrail latency.
- **asyncio.Task**: silence timeout is a cancellable task; reset on every RMS spike above threshold.

---

## Running the Application

```bash
# Backend
cd talent-lens-api
pip install -r requirements.txt   # or: uv sync
echo "OPENAI_API_KEY=sk-..."  > .env
echo "DEEPGRAM_API_KEY=..."   >> .env
uvicorn main:app --reload --host 0.0.0.0 --port 8001

# Frontend
cd talent-lens-web
npm install
npm start        # dev server at http://localhost:4200

# Deploy frontend
npm run build
firebase deploy  # Firebase Hosting: talent-lens-c10af
```

---

## Production Notes

- **Sessions are in-memory** — lost on server restart; swap `session_manager` for Redis
- **CORS** is currently `allow_origins=["*"]` — restrict in production
- **Python 3.12+** required
- **Angular 21** with standalone components (no NgModules), strict TypeScript
- **Max questions per interview**: 3 (configurable via `MAX_QUESTIONS`)
- **Audio format through system**: WebRTC → 16kHz s16 PCM (transcription) | TTS → 24kHz s16 PCM (playback)
