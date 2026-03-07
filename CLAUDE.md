# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Talent Lens is an agentic AI interview platform that conducts live video interviews using WebRTC for audio streaming, Deepgram for speech-to-text, and a multi-agent OpenAI system (openai-agents SDK) for question generation, evaluation, and report generation. It's a monorepo with a FastAPI Python backend and Angular frontend.

## Commands

### Backend (`talent-lens-api/`)

```bash
# Install dependencies
pip install -r requirements.txt
# OR with uv
uv sync

# Run dev server
uvicorn main:app --reload --host 0.0.0.0 --port 8001
```

Requires `.env` with `OPENAI_API_KEY` and `DEEPGRAM_API_KEY`.

### Frontend (`talent-lens-web/`)

```bash
npm install
npm start          # Dev server at http://localhost:4200
npm run build      # Production build to dist/talent-lens-web/browser/
npm run watch      # Dev build with file watching
npm test           # Karma + Jasmine unit tests
```

API URL is configured in `src/environments/environment.ts` (defaults to `http://127.0.0.1:8001/`). Note: `core.ts` hardcodes `localhost:8001` for WebRTC and WebSocket URLs.

### Deployment

```bash
cd talent-lens-web && npm run build
firebase deploy   # Deploys to Firebase Hosting (project: talent-lens-c10af)
```

## Architecture

### Communication Flow

1. Browser captures user media (camera + mic)
2. Browser sends WebRTC OFFER to `POST /offer` with a UUID `sessionId`
3. Backend creates `InterviewController` + peer connection, returns WebRTC ANSWER
4. Browser opens WebSocket to `/ws/{sessionId}` and sends `{"type": "start_interview"}`
5. Interview runs: AI speaks via WebSocket audio messages (base64 PCM), user audio flows via WebRTC → Deepgram batch transcription → transcripts back via WebSocket
6. After each response, 1.5-second silence triggers Deepgram transcription → evaluator agent scores the answer; next question is pre-fetched concurrently via `asyncio.gather`
7. After 3 questions, summary agent generates an `InterviewReport`; spoken feedback is played then `complete` is sent

### Backend Structure (`talent-lens-api/`)

Clean layered architecture: **Routes → Controllers → Services**

- **`main.py`** — FastAPI app, CORS (currently `allow_origins=["*"]`), router registration
- **`routes/`** — `webrtc.py` (HTTP: `/offer`, `/end-interview`) and `websocket.py` (`/ws/{session_id}`)
- **`controllers/interview_controller.py`** — Orchestrates interview flow; 1.5s silence timeout, `speech_cooldown` flag, no-response fallback (3 attempts → auto-advances), catches `InputGuardrailTripwireTriggered`
- **`services/`**:
  - `session_manager.py` — In-memory store of peer connections, WebSockets, controllers (use Redis in production)
  - `interview_service.py` — Multi-agent system: `interviewer_agent` (gpt-4o), `evaluator_agent` (gpt-4o, outputs `EvaluationResult` with score 0-10 + feedback), `summary_agent` (gpt-4o, outputs `InterviewReport`). Three guardrails using gpt-4o-mini: relevance (input), content safety (input), Angular topic (output). TTS via OpenAI TTS-1 (`alloy`, 24kHz PCM).
  - `transcription_service.py` — Deepgram Nova-2 batch (prerecorded) transcription; RMS VAD (threshold 500) resets silence timer; rejects audio <0.5s; filters non-English transcripts.

3 questions per interview; topics randomly chosen per session from 20 Angular topics (Components, DI, Routing, RxJS, Signals, Forms, HTTP, Testing, SSR, NgRx, Security, etc.).

### Frontend Structure (`talent-lens-web/src/app/`)

- **`core/services/core.ts`** — Main orchestration service: manages RTCPeerConnection, WebSocket, Web Audio API playback of PCM audio. Pre-warms AudioContext on user gesture (`prewarmAudio()`), mutes mic during AI speech to prevent echo. Exposes `messages$` and `isAiSpeaking$` observables.
- **`core/services/firebase.ts`** — Firebase integration service.
- **`core/components/home/`** — Primary interview UI: video grid (animated AI orb + user camera), transcript display, start/end controls, post-interview report display. Uses Angular Signals for reactive state.
- **`app.config.ts`** — Angular config with PrimeNG (Aura theme) setup
- **`app.routes.ts`** — Routes: `/home` (interview), `/about` (placeholder)

### WebSocket Message Protocol

**Server → Client**:
- `{type: "audio", text, audio: "<base64 PCM>", format: "pcm", sampleRate: 24000, channels: 1}` — AI speech
- `{type: "transcript", text, speaker: "user"}` — Transcribed user speech
- `{type: "evaluation", text: "Correct"|"Partially Correct"|"Incorrect", score: 0-10, feedback: "..."}` — Answer evaluation
- `{type: "report", overall_score, strengths: [...], areas_to_improve: [...]}` — Post-interview report
- `{type: "complete", message}` — Interview finished

**Client → Server**:
- `{type: "start_interview"}` — Begin interview after WebSocket connects

## Key Technical Notes

- **Session state is in-memory** (`InterviewState` Python dict) — lost on server restart; production should use Redis
- **Audio delivery**: AI speech goes via WebSocket (base64 PCM), not via WebRTC media track (which sends silence as a placeholder)
- **Transcription**: Deepgram Nova-2 batch/prerecorded API (not live streaming); audio is buffered then sent on silence
- **Silence timeout**: 1.5 seconds; no-response fallback after 3 consecutive empty transcriptions (~4.5s)
- **Echo prevention**: Frontend mutes mic during AI audio playback, backend clears audio buffer while `is_ai_speaking` or `speech_cooldown`
- **AudioContext**: Pre-warmed on user gesture in `prewarmAudio()` to avoid browser autoplay suspension
- **Concurrent processing**: Evaluation and next-question prefetch run in parallel via `asyncio.gather` (non-last questions)
- **Guardrails**: Off-topic or unsafe answers trigger a prompt to stay on topic rather than crashing the session
- **Backend port**: 8001 (frontend hardcodes `localhost:8001`)
- **Python version**: Requires 3.12+
- **Angular version**: 21 with standalone components (no NgModules), strict TypeScript
