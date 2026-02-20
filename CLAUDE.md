# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Talent Lens is an agentic AI interview platform that conducts live video interviews using WebRTC for audio streaming, Deepgram for real-time speech-to-text, and OpenAI GPT-4o for question generation and evaluation. It's a monorepo with a FastAPI Python backend and Angular frontend.

## Commands

### Backend (`talent-lens-api/`)

```bash
# Install dependencies
pip install -r requirements.txt
# OR with uv
uv sync

# Run dev server
uvicorn main:app --reload --host 0.0.0.0 --port 8000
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

API URL is configured in `src/environments/environment.ts` (defaults to `http://127.0.0.1:8000/`).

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
5. Interview runs: AI speaks via WebSocket audio messages (base64 PCM), user audio flows via WebRTC → Deepgram → transcripts back via WebSocket
6. After each response, 2-second silence triggers GPT-4o evaluation; 3 questions total then interview completes

### Backend Structure (`talent-lens-api/`)

Clean layered architecture: **Routes → Controllers → Services**

- **`main.py`** — FastAPI app, CORS (currently `allow_origins=["*"]`), router registration
- **`routes/`** — `webrtc.py` (HTTP: `/offer`, `/end-interview`) and `websocket.py` (`/ws/{session_id}`)
- **`controllers/interview_controller.py`** — Orchestrates interview flow, silence detection, AI speaking state, coordinates services
- **`services/`**:
  - `session_manager.py` — In-memory store of peer connections, WebSockets, controllers (use Redis in production)
  - `interview_service.py` — OpenAI integration (GPT-4o for questions/evaluation, "alloy" TTS at 24kHz)
  - `transcription_service.py` — Deepgram Nova-2 live transcription, audio resampling from WebRTC format to 16kHz mono

Interview is hardcoded for Angular architecture (3 questions max, GPT-4o, subject area: RxJS/Signals/Change Detection).

### Frontend Structure (`talent-lens-web/src/app/`)

- **`core/services/core.ts`** — Main orchestration service: manages RTCPeerConnection, WebSocket, Web Audio API playback of PCM audio. Exposes `messages$` and `isAiSpeaking$` observables.
- **`core/components/home/`** — Primary interview UI: video grid (animated AI orb + user camera), transcript display, start/end controls. Uses Angular Signals for reactive state.
- **`app.config.ts`** — Angular config with PrimeNG (Aura theme) setup
- **`app.routes.ts`** — Routes: `/home` (interview), `/about` (placeholder)

### WebSocket Message Protocol

**Server → Client**:
- `{type: "audio", text, audio: "<base64 PCM>", format: "pcm", sampleRate: 24000}` — AI speech
- `{type: "transcript", text, speaker: "user"}` — Transcribed user speech
- `{type: "evaluation", text: "Correct"|"Partially Correct"|"Incorrect"}` — Answer evaluation
- `{type: "complete", message}` — Interview finished

**Client → Server**:
- `{type: "start_interview"}` — Begin interview after WebSocket connects

## Key Technical Notes

- **Session state is in-memory** (`InterviewState` Python dict) — lost on server restart; production should use Redis
- **Audio delivery**: AI speech goes via WebSocket (base64 PCM), not via WebRTC media track (which sends silence as a placeholder)
- **Python version**: Requires 3.12+
- **Angular version**: 21.1 with standalone components (no NgModules), strict TypeScript
