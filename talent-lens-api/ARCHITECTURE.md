# Talent Lens API — Architecture

## Project Structure

```
talent-lens-api/
├── main.py                          # FastAPI entry point (CORS, routers, health check)
├── requirements.txt                 # Python dependencies
├── .env                             # OPENAI_API_KEY, DEEPGRAM_API_KEY
├── controllers/
│   ├── __init__.py
│   └── interview_controller.py     # Interview flow, silence detection, AI speaking state
├── services/
│   ├── __init__.py
│   ├── interview_service.py        # Multi-agent AI: interviewer, evaluator, summary agents
│   ├── transcription_service.py    # Deepgram Nova-2 batch transcription + RMS VAD
│   └── session_manager.py          # In-memory session store (WebRTC, WebSocket, controllers)
└── routes/
    ├── __init__.py
    ├── webrtc.py                   # POST /offer, POST /end-interview
    └── websocket.py                # WS /ws/{session_id}
```

## Architecture Overview

Clean layered architecture: **Routes → Controllers → Services**

### `main.py`
FastAPI app initialization, CORS (`allow_origins=["*"]`), router registration, health-check endpoint at `GET /`.

### `routes/`
- **`webrtc.py`** — `POST /offer` (WebRTC SDP exchange, starts audio transcription), `POST /end-interview` (session cleanup)
- **`websocket.py`** — `WS /ws/{session_id}` (bidirectional JSON messaging, starts interview on `start_interview` command)

### `controllers/interview_controller.py`
Orchestrates the full interview flow for a single session:
- Tracks `is_ai_speaking` and `speech_cooldown` flags to prevent echo feedback
- **Silence detection** — 1.5-second silence timeout (`asyncio.Task`) triggers batch transcription
- **No-response fallback** — after 3 consecutive empty transcriptions (~4.5s), auto-advances with a placeholder answer
- Concurrent evaluation + question prefetch via `asyncio.gather` (non-last questions)
- Catches `InputGuardrailTripwireTriggered` and prompts candidate to stay on topic
- Sends post-interview report and spoken summary when all questions are complete
- `AudioStreamTrack` — placeholder silent WebRTC audio track (AI audio goes over WebSocket)

### `services/interview_service.py`
Multi-agent system using the **openai-agents SDK**:

#### Agents

| Agent | Model | Role |
|---|---|---|
| `interviewer_agent` | gpt-4o | Greets candidate, asks one Angular question per turn, never repeats |
| `evaluator_agent` | gpt-4o | Scores answer 0–10, classifies Correct/Partially Correct/Incorrect, writes feedback |
| `summary_agent` | gpt-4o | Generates `InterviewReport` from all Q&A pairs |

Lightweight guardrail agents use **gpt-4o-mini**:

| Guardrail | Type | Purpose |
|---|---|---|
| `relevance_guardrail` | Input | Rejects off-topic (non-software) responses |
| `content_safety_guardrail` | Input | Rejects offensive or inappropriate content |
| `angular_output_guardrail` | Output | Ensures generated questions stay in Angular ecosystem |

#### Pydantic output models

```python
class EvaluationResult(BaseModel):
    score: int            # 0-10
    evaluation: Literal["Correct", "Partially Correct", "Incorrect"]
    feedback: str         # one-sentence constructive feedback

class InterviewReport(BaseModel):
    overall_score: float  # average of all scores, out of 10
    strengths: list[str]  # 2-3 bullets
    areas_to_improve: list[str]  # 2-3 bullets
    spoken_feedback: str  # TTS-friendly 3-4 sentence summary
```

#### `InterviewState`
In-memory state per session:
- Picks random topics from 20 `ANGULAR_TOPICS` (shuffled per session, no repeats)
- Tracks `qa_pairs`, `used_questions`, interviewer conversation history
- `generate_speech()` — OpenAI TTS-1, `alloy` voice, 24kHz mono PCM

### `services/transcription_service.py`
- Receives raw WebRTC audio frames, resamples to 16kHz mono (s16) using `av.AudioResampler`
- **RMS-based VAD** — threshold 500; triggers `handle_speech_activity` to reset silence timer
- **Batch transcription** — sends buffered WAV to Deepgram Nova-2 prerecorded API on silence timeout
- Rejects audio shorter than 0.5s
- Filters non-English transcripts (detects non-Latin scripts, requires ≥80% Latin letters)
- `clear_buffer()` — discards buffered audio during AI speech to avoid transcribing echo

### `services/session_manager.py`
Centralised in-memory store for peer connections, WebSockets, and controllers. Use Redis in production.

## Request Flow

```
Browser                         Backend
  |                               |
  |-- POST /offer (SDP + UUID) -->|  create InterviewController
  |<-- SDP answer ---------------|  start transcription task
  |                               |
  |-- WS /ws/{id} -------------->|
  |-- {type:"start_interview"} -->|  ask interviewer_agent for Q1
  |                               |
  |<-- {type:"audio"} -----------|  TTS PCM base64
  |    (mic muted by frontend)    |
  |-- WebRTC audio (mic) ------->|  buffer frames, RMS VAD
  |                               |  [1.5s silence]
  |                               |  → Deepgram batch transcribe
  |                               |  → evaluator_agent (+ guardrails)
  |                               |  → interviewer_agent prefetch Q2 concurrently
  |<-- {type:"transcript"} ------|
  |<-- {type:"evaluation"} ------|
  |<-- {type:"audio"} -----------|  next question TTS
  |    ... (repeat for 3 Qs) ... |
  |<-- {type:"report"} ----------|  InterviewReport
  |<-- {type:"audio"} -----------|  spoken_feedback TTS
  |<-- {type:"complete"} --------|
  |                               |
  |-- POST /end-interview ------->|  cleanup session
```

## WebSocket Message Protocol

**Server → Client:**

| Type | Fields |
|---|---|
| `audio` | `text`, `audio` (base64 PCM), `format: "pcm"`, `sampleRate: 24000`, `channels: 1` |
| `transcript` | `text`, `speaker: "user"` |
| `evaluation` | `text` (Correct/Partially Correct/Incorrect), `score` (0-10), `feedback` |
| `report` | `overall_score`, `strengths[]`, `areas_to_improve[]` |
| `complete` | `message` |

**Client → Server:**

| Type | Description |
|---|---|
| `start_interview` | Begin interview |

## Running the Application

```bash
# Install
pip install -r requirements.txt   # or: uv sync

# Environment
echo "OPENAI_API_KEY=..." > .env
echo "DEEPGRAM_API_KEY=..." >> .env

# Run
uvicorn main:app --reload --host 0.0.0.0 --port 8001
```

## Notes

- **Sessions are in-memory** — lost on restart; use Redis in production
- **Python 3.12+** required
- **Angular topics pool** — 20 topics, shuffled per session; interviewer picks from the list without repeating
- Max questions per interview: **3**
