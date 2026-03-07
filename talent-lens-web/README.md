# Talent Lens — Frontend

Angular 21 frontend for the Talent Lens AI interview platform.

## Development

```bash
npm install
npm start          # dev server at http://localhost:4200
npm run build      # production build → dist/talent-lens-web/browser/
npm run watch      # dev build with file watching
npm test           # Karma + Jasmine unit tests
```

API URL is configured in `src/environments/environment.ts` (defaults to `http://127.0.0.1:8001/`).

## Project Structure

```
src/app/
├── app.ts                         # Root component
├── app.config.ts                  # Angular config (PrimeNG Aura theme)
├── app.routes.ts                  # Routes: /home, /about
└── core/
    ├── services/
    │   ├── core.ts                # Main orchestration service
    │   └── firebase.ts            # Firebase integration
    └── components/
        ├── home/                  # Interview UI (home.ts / home.html / home.scss)
        └── about/                 # Placeholder about page
```

## Core Service (`core/services/core.ts`)

Manages all real-time communication:

- **WebRTC** — creates `RTCPeerConnection`, sends SDP offer to `/offer`, sets remote answer
- **WebSocket** — connects to `/ws/{sessionId}`, sends `start_interview`, receives messages
- **AudioContext** — pre-warmed on user gesture (`prewarmAudio()`), plays 16-bit PCM audio from AI
- **Mic control** — mutes microphone during AI speech to prevent echo feedback

Exposes two observables:
- `messages$` — all `InterviewMessage` events from the server
- `isAiSpeaking$` — `true` while AI audio is playing

### `InterviewMessage` interface

```typescript
{
  type: 'audio' | 'transcript' | 'evaluation' | 'report' | 'complete';
  text?: string;
  audio?: string;        // base64 PCM (audio messages only)
  sampleRate?: number;   // 24000
  channels?: number;
  speaker?: string;      // 'user' (transcript messages)
  score?: number;        // 0-10 (evaluation messages)
  feedback?: string;     // one-sentence feedback (evaluation messages)
  overall_score?: number;         // out of 10 (report messages)
  strengths?: string[];           // report messages
  areas_to_improve?: string[];    // report messages
  message?: string;               // complete messages
}
```

## Home Component (`core/components/home/`)

Primary interview UI using Angular Signals for reactive state:

| Signal | Purpose |
|---|---|
| `connectionStatus` | Status bar text |
| `interviewActive` | Controls button visibility |
| `isAiSpeaking` | Drives animated AI orb |
| `currentQuestion` | Progress tracker (out of 3) |
| `aiMessage` | Latest AI question text |
| `userTranscript` | Latest transcribed user response |
| `interviewReport` | Final report data (post-interview) |

### Interview lifecycle

1. `ngOnInit` — requests `getUserMedia` with echo cancellation, noise suppression, 16kHz mono
2. `startInterview()` — pre-warms AudioContext, creates WebRTC peer connection, waits 500ms for WebSocket, sends `start_interview`
3. Messages handled in `handleMessage()` — updates signals based on message type
4. `endInterview()` — stops all tracks, calls `/end-interview`, resets signals

## WebSocket Message Protocol

**Server → Client:**

| Type | Fields | Description |
|---|---|---|
| `audio` | `text`, `audio` (base64 PCM), `sampleRate`, `channels` | AI question/response audio |
| `transcript` | `text`, `speaker: "user"` | Transcribed user speech |
| `evaluation` | `text`, `score` (0-10), `feedback` | Answer evaluation result |
| `report` | `overall_score`, `strengths[]`, `areas_to_improve[]` | Post-interview report |
| `complete` | `message` | Interview finished |

**Client → Server:**

| Type | Description |
|---|---|
| `start_interview` | Begin interview after WebSocket connects |

## Notes

- Angular 21 with standalone components — no NgModules
- Strict TypeScript enabled
- Backend expected at `http://localhost:8001` / `ws://localhost:8001`
