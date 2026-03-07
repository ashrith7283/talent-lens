# Talent Lens

An agentic AI interview platform that conducts live video interviews, evaluates candidate responses in real time, and generates a comprehensive post-interview report.

## Overview

Talent Lens uses WebRTC for audio streaming, Deepgram for speech-to-text, and a multi-agent OpenAI system (openai-agents SDK) for question generation, answer evaluation, and report generation. It is a monorepo with a FastAPI Python backend and an Angular frontend.

## Repository Structure

```
talent-lens/
├── talent-lens-api/     # FastAPI backend (Python 3.12+)
└── talent-lens-web/     # Angular 21 frontend
```

## Quick Start

### Backend

```bash
cd talent-lens-api
pip install -r requirements.txt   # or: uv sync
uvicorn main:app --reload --host 0.0.0.0 --port 8001
```

Create a `.env` file with:
```
OPENAI_API_KEY=your_openai_api_key
DEEPGRAM_API_KEY=your_deepgram_api_key
```

### Frontend

```bash
cd talent-lens-web
npm install
npm start   # dev server at http://localhost:4200
```

## Key Features

- **Live WebRTC audio** — browser mic captured and streamed to backend
- **Real-time STT** — Deepgram Nova-2 batch transcription at ~85% accuracy
- **Multi-agent AI** — separate agents for interviewing, evaluating, and summarising
- **Input/Output guardrails** — relevance, content safety, and on-topic output checks
- **Silence detection** — 1.5-second silence triggers answer processing
- **Post-interview report** — overall score, strengths, and areas to improve
- **Echo suppression** — mic muted during AI speech, AudioContext pre-warmed on user gesture

## Communication Flow

1. Browser captures camera + mic; user clicks Start
2. `POST /offer` — browser sends WebRTC SDP offer with a UUID `sessionId`
3. Backend creates `InterviewController` + peer connection, returns WebRTC answer
4. Browser opens WebSocket to `/ws/{sessionId}` and sends `{"type": "start_interview"}`
5. Interviewer agent greets candidate and asks first question via TTS (base64 PCM over WebSocket)
6. User answers; 1.5-second silence triggers Deepgram batch transcription
7. Evaluator agent scores the answer (0–10) and classifies it; next question is pre-fetched concurrently
8. After 3 questions, summary agent generates a full report; spoken feedback is played via TTS
9. `POST /end-interview` — cleans up session

## Deployment

```bash
cd talent-lens-web && npm run build
firebase deploy   # Firebase Hosting — project: talent-lens-c10af
```

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Angular 21, PrimeNG (Aura), Angular Signals |
| Backend | FastAPI, Python 3.12+, aiortc |
| AI Agents | openai-agents SDK, GPT-4o, GPT-4o-mini |
| STT | Deepgram Nova-2 (batch/prerecorded) |
| TTS | OpenAI TTS-1 (`alloy` voice, 24kHz PCM) |
| Audio Transport | WebRTC (user mic) + WebSocket (AI speech) |
