from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from aiortc import RTCPeerConnection, RTCSessionDescription, MediaStreamTrack
import asyncio
import os
import uuid
import av
import base64
import threading
from dotenv import load_dotenv
from deepgram import DeepgramClient, LiveTranscriptionEvents, LiveOptions

from app import get_or_create_session, remove_session, InterviewState

# Load environment variables
load_dotenv()

app = FastAPI()

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_methods=["*"],
    allow_headers=["*"],
)

# Store connections for the session
pcs: dict[str, RTCPeerConnection] = {}

# Store WebSocket connections for sending audio back
websockets: dict[str, WebSocket] = {}

# Initialize Deepgram
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")

# Store the main event loop reference
main_loop: asyncio.AbstractEventLoop | None = None


@app.on_event("startup")
async def startup_event():
    """Store the main event loop reference on startup."""
    global main_loop
    main_loop = asyncio.get_running_loop()


class InterviewController:
    """Controls the interview flow for a single session."""
    
    def __init__(self, session_id: str, pc: RTCPeerConnection):
        self.session_id = session_id
        self.pc = pc
        self.interview = get_or_create_session(session_id)
        self.is_ai_speaking = False
        self.transcript_buffer = ""
        self.silence_timer = None
        self.speech_cooldown = False  # Add cooldown flag
        
    async def start_interview(self):
        """Kick off the interview with the first question."""
        first_question = await self.interview.get_next_question()
        print(f"AI: {first_question}")
        await self.speak(first_question)
    
    async def speak(self, text: str):
        """Convert text to speech and send to client via WebSocket."""
        self.is_ai_speaking = True
        self.speech_cooldown = True  # Start cooldown
        try:
            audio_data = await self.interview.generate_speech(text)
            print(f"[TTS] Generated {len(audio_data)} bytes of audio")
            
            # Calculate audio duration (24000 sample rate, 16-bit = 2 bytes per sample)
            audio_duration = len(audio_data) / (24000 * 2)
            
            # Send audio to client via WebSocket
            ws = websockets.get(self.session_id)
            if ws:
                await ws.send_json({
                    "type": "audio",
                    "text": text,
                    "audio": base64.b64encode(audio_data).decode('utf-8'),
                    "format": "pcm",
                    "sampleRate": 24000,
                    "channels": 1
                })
                print(f"[{self.session_id}] Sent audio to client (duration: {audio_duration:.1f}s)")
                
                # Wait for audio to finish playing + small buffer
                await asyncio.sleep(audio_duration + 0.5)
            else:
                print(f"[{self.session_id}] No WebSocket connection found")
        finally:
            self.is_ai_speaking = False
            # Add extra cooldown to avoid catching echo
            await asyncio.sleep(0.5)
            self.speech_cooldown = False
    
    async def on_user_speech(self, transcript: str):
        """Handle transcribed user speech."""
        # Check both speaking and cooldown
        if self.is_ai_speaking or self.speech_cooldown:
            print(f"[{self.session_id}] Ignoring speech during AI speaking/cooldown")
            return
            
        if self.interview.is_complete:
            return
            
        print(f"User: {transcript}")
        
        # Send transcript to frontend
        ws = websockets.get(self.session_id)
        if ws:
            await ws.send_json({
                "type": "transcript",
                "text": transcript,
                "speaker": "user"
            })
        
        # Get AI response (feedback + next question)
        ai_response = await self.interview.get_next_question(transcript)
        print(f"AI: {ai_response}")
        
        # Speak the response
        await self.speak(ai_response)
        
        # Check if interview is complete
        if self.interview.is_complete:
            print(f"Interview {self.session_id} completed!")
            if ws:
                await ws.send_json({
                    "type": "complete",
                    "message": "Interview completed!"
                })


# Store active interview controllers
controllers: dict[str, InterviewController] = {}


def schedule_coroutine(coro):
    """Schedule a coroutine to run on the main event loop from a sync context."""
    global main_loop
    if main_loop is not None:
        asyncio.run_coroutine_threadsafe(coro, main_loop)
    else:
        print("Error: Main event loop not available")


async def transcribe_audio(track: MediaStreamTrack, session_id: str):
    """Transcribe audio and feed to interview controller."""
    dg_client = DeepgramClient(api_key=DEEPGRAM_API_KEY)
    controller = controllers.get(session_id)
    
    if not controller:
        print(f"No controller found for session {session_id}")
        return

    dg_connection = None
    
    try:
        dg_connection = dg_client.listen.live.v("1")

        options = LiveOptions(
            model="nova-2",
            language="en-US",
            smart_format=True,
            encoding="linear16",
            channels=1,
            sample_rate=16000,
            interim_results=True,
            utterance_end_ms="1500",
            vad_events=True,
        )

        def on_message(self, result, **kwargs):
            sentence = result.channel.alternatives[0].transcript
            if not sentence:
                return
            
            if result.is_final:
                print(f"User (Final): {sentence}")
                # Use schedule_coroutine to safely call async function
                schedule_coroutine(controller.on_user_speech(sentence))
            else:
                print(f"[Partial]: {sentence}")

        def on_error(self, error, **kwargs):
            print(f"Deepgram Error: {error}")

        def on_open(self, open, **kwargs):
            print(f"[{session_id}] Deepgram connection opened")

        def on_close(self, close, **kwargs):
            print(f"[{session_id}] Deepgram connection closed")

        dg_connection.on(LiveTranscriptionEvents.Transcript, on_message)
        dg_connection.on(LiveTranscriptionEvents.Error, on_error)
        dg_connection.on(LiveTranscriptionEvents.Open, on_open)
        dg_connection.on(LiveTranscriptionEvents.Close, on_close)

        if not dg_connection.start(options):
            print("Failed to start Deepgram connection")
            return

        resampler = None

        while True:
            frame = await track.recv()
            
            if resampler is None:
                resampler = av.AudioResampler(
                    format='s16',
                    layout='mono',
                    rate=16000
                )
                print(f"[{session_id}] Audio input: {frame.sample_rate}Hz, {frame.layout.name}, format={frame.format.name}")
            
            resampled_frames = resampler.resample(frame)
            
            for f in resampled_frames:
                audio_bytes = f.to_ndarray().tobytes()
                dg_connection.send(audio_bytes)

    except Exception as e:
        print(f"Transcription Error: {e}")
    finally:
        if dg_connection:
            dg_connection.finish()


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    """WebSocket endpoint for real-time audio and message communication."""
    await websocket.accept()
    websockets[session_id] = websocket
    print(f"[{session_id}] WebSocket connected")
    
    try:
        while True:
            data = await websocket.receive_text()
            print(f"[{session_id}] Received: {data}")
    except WebSocketDisconnect:
        print(f"[{session_id}] WebSocket disconnected")
    finally:
        if session_id in websockets:
            del websockets[session_id]


@app.post("/offer")
async def receive_offer(request: Request):
    """Handle WebRTC offer and start interview session."""
    params = await request.json()
    offer = RTCSessionDescription(sdp=params["sdp"], type=params["type"])
    
    session_id = str(uuid.uuid4())

    pc = RTCPeerConnection()
    pcs[session_id] = pc
    
    controller = InterviewController(session_id, pc)
    controllers[session_id] = controller

    @pc.on("connectionstatechange")
    async def on_connectionstatechange():
        print(f"[{session_id}] Connection state: {pc.connectionState}")
        if pc.connectionState == "connected":
            await asyncio.sleep(0.5)
            await controller.start_interview()
        elif pc.connectionState == "failed" or pc.connectionState == "closed":
            await cleanup_session(session_id)

    @pc.on("track")
    def on_track(track):
        print(f"[{session_id}] Received {track.kind} track")
        if track.kind == "audio":
            asyncio.ensure_future(transcribe_audio(track, session_id))

    await pc.setRemoteDescription(offer)
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)

    return {
        "sdp": pc.localDescription.sdp,
        "type": pc.localDescription.type,
        "sessionId": session_id
    }


@app.post("/end-interview")
async def end_interview(request: Request):
    """End an interview session."""
    params = await request.json()
    session_id = params.get("sessionId")
    
    if session_id:
        await cleanup_session(session_id)
    
    return {"status": "ended"}


async def cleanup_session(session_id: str):
    """Clean up all resources for a session."""
    if session_id in pcs:
        await pcs[session_id].close()
        del pcs[session_id]
    
    if session_id in controllers:
        del controllers[session_id]
    
    if session_id in websockets:
        del websockets[session_id]
    
    remove_session(session_id)
    print(f"[{session_id}] Session cleaned up")
