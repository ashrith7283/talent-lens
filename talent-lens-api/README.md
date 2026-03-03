# Talent Lens API

Real-time AI-powered interview platform with WebRTC and voice interaction.

## 🚀 Quick Start

```bash
# Install dependencies
uv pip install -r requirements.txt

# Set up environment variables
cp .env.example .env  # Add your API keys

# Run the server
uv run uvicorn main:app --reload --host 0.0.0.0 --port 8001
```

## 📁 Project Structure

```
talent-lens-api/
├── main.py                          # FastAPI application entry point
├── requirements.txt                 # Python dependencies
├── ARCHITECTURE.md                  # Detailed architecture documentation
│
├── controllers/                     # Request handlers and flow control
│   └── interview_controller.py     # Interview flow management
│
├── services/                        # Business logic
│   ├── interview_service.py        # Interview state and AI logic
│   ├── transcription_service.py    # Deepgram audio transcription
│   └── session_manager.py          # Session and connection management
│
└── routes/                          # API endpoints
    ├── webrtc.py                   # WebRTC endpoints
    └── websocket.py                # WebSocket endpoints
```

## 🔑 Environment Variables

Create a `.env` file with:

```env
OPENAI_API_KEY=your_openai_api_key
DEEPGRAM_API_KEY=your_deepgram_api_key
```

## 📚 Documentation

See [ARCHITECTURE.md](./ARCHITECTURE.md) for detailed information about:
- Code organization
- Request flow
- Architecture decisions
- Scalability notes

## 🛠️ Tech Stack

- **FastAPI** - Web framework
- **WebRTC (aiortc)** - Real-time communication
- **OpenAI** - AI interview questions and TTS
- **Deepgram** - Real-time audio transcription
- **WebSockets** - Bidirectional communication

## 🏗️ Development

The codebase follows a clean architecture pattern:
- **Routes**: Handle HTTP/WebSocket requests
- **Controllers**: Manage business flow and state
- **Services**: Implement core business logic
- **Models**: (Future) Data structures

This separation makes the code:
- Easy to test
- Easy to maintain
- Easy to scale
- Easy to understand
