"""Interview controller for managing interview flow and interactions."""
import asyncio
import base64
from fastapi import WebSocket
from aiortc import RTCPeerConnection
from services.interview_service import get_or_create_session
from services.transcription_service import TranscriptionService
from aiortc import MediaStreamTrack
from av import AudioFrame
import numpy as np


class InterviewController:
    """Controls the interview flow for a single session."""
    
    def __init__(self, session_id: str, pc: RTCPeerConnection, websocket: WebSocket = None):
        self.session_id = session_id
        self.pc = pc
        self.websocket = websocket
        self.interview = get_or_create_session(session_id)
        self.is_ai_speaking = False
        self.speech_cooldown = False
        self.last_transcript_time = None
        self.silence_timeout_task = None
        self.main_loop = None  # Store main event loop reference
        
        # Initialize transcription service
        self.transcription_service = TranscriptionService(
            session_id=session_id,
            on_transcript=self.handle_transcript
        )
        
        # Audio track for AI responses
        self.audio_track = None
    
    def set_main_loop(self, loop):
        """Set the main event loop for async operations."""
        self.main_loop = loop
    
    def set_websocket(self, websocket: WebSocket | None):
        """Set the WebSocket connection for this session."""
        self.websocket = websocket
        
    async def start_interview(self):
        """Kick off the interview with the first question."""
        first_question = await self.interview.get_next_question()
        print(f"[{self.session_id}] AI: {first_question}")
        await self.speak(first_question)
    
    async def speak(self, text: str):
        """Convert text to speech and send to client via WebSocket."""
        self.is_ai_speaking = True
        self.speech_cooldown = True
        
        try:
            audio_data = await self.interview.generate_speech(text)
            print(f"[{self.session_id}] TTS: Generated {len(audio_data)} bytes of audio")
            
            # Calculate audio duration (24000 sample rate, 16-bit = 2 bytes per sample)
            audio_duration = len(audio_data) / (24000 * 2)
            
            # Send audio to client via WebSocket
            if self.websocket:
                await self.websocket.send_json({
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
            
            # Start silence timeout timer after AI finishes speaking
            self._reset_silence_timeout()
    
    def _reset_silence_timeout(self):
        """Reset the 2-second silence timeout."""
        # Cancel existing timeout if any
        if self.silence_timeout_task:
            self.silence_timeout_task.cancel()
        
        # Start new timeout
        self.silence_timeout_task = asyncio.create_task(self._silence_timeout())
    
    async def _silence_timeout(self):
        """Wait 2 seconds of silence, then process the user's complete response."""
        try:
            await asyncio.sleep(2.0)
            
            # If we reach here, user has been silent for 2 seconds
            if not self.is_ai_speaking and not self.speech_cooldown and not self.interview.is_complete:
                # Get the complete buffered transcript
                full_transcript = self.transcription_service.get_buffered_transcript()
                
                if full_transcript:
                    print(f"[{self.session_id}] Processing complete response: {full_transcript}")
                    await self.on_user_speech(full_transcript)
                else:
                    print(f"[{self.session_id}] No user response detected, asking next question")
                    # Only ask next question if not complete
                    if not self.interview.is_complete and self.interview.question_count < self.interview.max_questions:
                        ai_response = await self.interview.get_next_question()
                        print(f"[{self.session_id}] AI: {ai_response}")
                        await self.speak(ai_response)
                    elif self.interview.question_count >= self.interview.max_questions:
                        self.interview.is_complete = True
                        print(f"[{self.session_id}] Interview completed!")
                        if self.websocket:
                            await self.websocket.send_json({
                                "type": "complete",
                                "message": "Interview completed!"
                            })
        except asyncio.CancelledError:
            # Timeout was cancelled (user is still speaking)
            pass
    
    async def on_user_speech(self, transcript: str):
        """Handle transcribed user speech."""
        # Cancel silence timeout since user is speaking
        if self.silence_timeout_task:
            self.silence_timeout_task.cancel()
        
        # Check both speaking and cooldown
        if self.is_ai_speaking or self.speech_cooldown:
            print(f"[{self.session_id}] Ignoring speech during AI speaking/cooldown")
            return
            
        if self.interview.is_complete:
            return
            
        print(f"[{self.session_id}] User: {transcript}")
        
        # Send transcript to frontend
        if self.websocket:
            await self.websocket.send_json({
                "type": "transcript",
                "text": transcript,
                "speaker": "user"
            })
        
        # Add user answer to history FIRST (needed for evaluation context)
        self.interview.history.append({"role": "user", "content": transcript})
        
        # Evaluate the answer (returns: "Correct", "Partially Correct", or "Incorrect")
        evaluation = await self.interview.evaluate_answer(transcript)
        print(f"[{self.session_id}] Evaluation: {evaluation}")
        
        # Send evaluation to frontend
        if self.websocket:
            await self.websocket.send_json({
                "type": "evaluation",
                "text": evaluation
            })
        
        # Increment question count after evaluation
        self.interview.question_count += 1
        
        # Check if interview is complete BEFORE getting next question
        if self.interview.question_count >= self.interview.max_questions:
            self.interview.is_complete = True
            print(f"[{self.session_id}] Interview completed! (All questions answered)")
            if self.websocket:
                await self.websocket.send_json({
                    "type": "complete",
                    "message": "Interview completed!"
                })
            return
        
        # Get next question
        ai_response = await self.interview.get_next_question()
        print(f"[{self.session_id}] AI: {ai_response}")
        
        # Speak the response
        await self.speak(ai_response)
    
    async def handle_transcript(self, transcript: str):
        """Handle incoming transcription from Deepgram."""
        print(f"[{self.session_id}] Transcript chunk received: {transcript}")
        # Don't call on_user_speech here - wait for silence timeout to collect full response
    
    def create_audio_track(self) -> MediaStreamTrack:
        """Create an audio track for AI responses."""
        if not self.audio_track:
            self.audio_track = AudioStreamTrack()
        return self.audio_track


class AudioStreamTrack(MediaStreamTrack):
    """Custom audio track for streaming AI audio responses."""
    
    kind = "audio"
    
    def __init__(self):
        super().__init__()
        self.sample_rate = 48000
        self.channels = 1
        
    async def recv(self):
        """Generate audio frames."""
        # Generate silence for now
        # Replace with actual AI-generated audio
        samples = np.zeros((480,), dtype=np.int16)  # 10ms at 48kHz
        frame = AudioFrame.from_ndarray(samples, format='s16', layout='mono')
        frame.sample_rate = self.sample_rate
        frame.pts = getattr(self, '_timestamp', 0)
        self._timestamp = getattr(self, '_timestamp', 0) + 480
        return frame
