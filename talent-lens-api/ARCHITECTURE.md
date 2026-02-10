# Talent Lens API - Code Structure

## 📁 Project Structure

```
talent-lens-api/
├── main.py                          # FastAPI application entry point
├── requirements.txt                 # Python dependencies
├── .env                            # Environment variables
├── controllers/                     # Request handlers and flow control
│   ├── __init__.py
│   └── interview_controller.py     # Interview flow management
├── services/                        # Business logic
│   ├── __init__.py
│   ├── interview_service.py        # Interview state and AI logic
│   ├── transcription_service.py    # Deepgram audio transcription
│   └── session_manager.py          # Session and connection management
└── routes/                          # API endpoints
    ├── __init__.py
    ├── webrtc.py                   # WebRTC endpoints
    └── websocket.py                # WebSocket endpoints
```

## 🏗️ Architecture Overview

### **main.py**
- FastAPI application initialization
- CORS middleware setup
- Router registration
- Event loop management

### **controllers/**
- **interview_controller.py**: Manages the interview flow, AI speaking state, and user interaction handling

### **services/**
- **interview_service.py**: Interview state management, OpenAI integration for questions and TTS
- **transcription_service.py**: Real-time audio transcription using Deepgram
- **session_manager.py**: Centralized management of WebRTC connections, WebSockets, and controllers

### **routes/**
- **webrtc.py**: Handles WebRTC offer/answer and interview session lifecycle
- **websocket.py**: Real-time communication for audio and transcripts

## 🚀 Running the Application

### Development
```bash
# Install dependencies
pip install -r requirements.txt

# Run the server
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### Environment Variables
Create a `.env` file with:
```
OPENAI_API_KEY=your_openai_api_key
DEEPGRAM_API_KEY=your_deepgram_api_key
```

## 🔄 Request Flow

1. **WebRTC Connection** (`POST /offer`)
   - Client sends WebRTC offer
   - Server creates session and peer connection
   - Returns answer with session ID

2. **WebSocket Connection** (`WS /ws/{session_id}`)
   - Client connects WebSocket with session ID
   - Used for bidirectional audio and transcript streaming

3. **Interview Flow**
   - Audio track received → Transcription Service
   - User speech transcribed → Interview Controller
   - AI generates response → TTS → Client

4. **Session Cleanup** (`POST /end-interview`)
   - Closes peer connection
   - Removes all session data

## 🎯 Key Features

- **Separation of Concerns**: Clear separation between routes, controllers, and services
- **Session Management**: Centralized session handling with SessionManager
- **Error Handling**: Graceful cleanup of resources
- **Scalability**: Modular design for easy extension
- **Type Hints**: Full type annotations for better code quality

## 📝 Notes

- Sessions are stored in memory (use Redis for production)
- WebRTC connections are managed per session
- Audio transcription runs asynchronously
- AI responses are converted to speech and streamed back
