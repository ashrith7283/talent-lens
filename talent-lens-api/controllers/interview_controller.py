"""Interview controller for managing interview flow and interactions."""
import asyncio
import base64
from fastapi import WebSocket
from aiortc import RTCPeerConnection
from services.interview_service import get_or_create_session
from services.transcription_service import TranscriptionService
from agents.exceptions import InputGuardrailTripwireTriggered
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
        self.silence_timeout_seconds = 1.2
        self._no_response_attempts = 0   # consecutive empty transcriptions
        self._max_no_response_attempts = 3  # after this many (~4.5s), move on
        self.main_loop = None  # Store main event loop reference

        # Initialize transcription service
        self.transcription_service = TranscriptionService(
            session_id=session_id,
            on_speech_activity=self.handle_speech_activity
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
        first_question = await self.interview.get_next_question(is_first=True)
        print(f"[{self.session_id}] AI: {first_question}")
        await self.speak(first_question)

    async def speak(self, text: str, audio_data: bytes = None):
        """Convert text to speech and send to client via WebSocket."""
        self.is_ai_speaking = True
        self.speech_cooldown = True
        self.transcription_service.clear_buffer()

        try:
            if audio_data is None:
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

                # Wait for audio to finish playing + small buffer for network/playback
                await asyncio.sleep(audio_duration + 0.2)
            else:
                print(f"[{self.session_id}] No WebSocket connection found")

        finally:
            self.is_ai_speaking = False
            self.transcription_service.clear_buffer()
            # Short cooldown to avoid capturing echo
            await asyncio.sleep(0.2)
            self.speech_cooldown = False

            # Start silence timeout timer after AI finishes speaking
            self._reset_silence_timeout()

    def _reset_silence_timeout(self):
        """Reset the 2-second silence timeout."""
        if self.silence_timeout_task:
            self.silence_timeout_task.cancel()
        self.silence_timeout_task = asyncio.create_task(self._silence_timeout())

    async def _silence_timeout(self):
        """Wait 2 seconds of silence, then process the user's complete response."""
        try:
            await asyncio.sleep(self.silence_timeout_seconds)

            if not self.is_ai_speaking and not self.speech_cooldown and not self.interview.is_complete:
                full_transcript = await self.transcription_service.transcribe_buffered()

                if full_transcript:
                    self._no_response_attempts = 0
                    self.silence_timeout_task = None
                    await self.on_user_speech(full_transcript)
                else:
                    self._no_response_attempts += 1
                    self.silence_timeout_task = None

                    if self._no_response_attempts >= self._max_no_response_attempts:
                        # Candidate silent too long — skip and move on
                        self._no_response_attempts = 0
                        print(f"[{self.session_id}] No response after {self._max_no_response_attempts} attempts — skipping")
                        await self.on_user_speech("I don't have an answer for this one.")
                    else:
                        self._reset_silence_timeout()
        except asyncio.CancelledError:
            pass

    async def on_user_speech(self, transcript: str):
        """Handle transcribed user speech."""
        current_task = asyncio.current_task()
        if self.silence_timeout_task and self.silence_timeout_task is not current_task:
            self.silence_timeout_task.cancel()

        if self.is_ai_speaking or self.speech_cooldown:
            print(f"[{self.session_id}] Ignoring speech during AI speaking/cooldown")
            return

        if self.interview.is_complete:
            return

        print(f"[{self.session_id}] User final response: {transcript}")

        # Send transcript to frontend
        if self.websocket:
            await self.websocket.send_json({
                "type": "transcript",
                "text": transcript,
                "speaker": "user"
            })

        # Determine whether we'll need a next question so we can prefetch concurrently
        is_last_question = (self.interview.question_count + 1) >= self.interview.max_questions

        next_audio: bytes | None = None

        try:
            if is_last_question:
                # Last question: just evaluate, no need to prefetch next question
                eval_result = await self.interview.evaluate_answer(transcript)
                next_question = None
            else:
                # Not the last question: run evaluation and next-question+TTS concurrently.
                # TTS generation is chained after question fetch so audio is ready
                # by the time evaluation finishes — no extra wait before speaking.
                async def _question_and_tts():
                    q = await self.interview.get_next_question()
                    audio = await self.interview.generate_speech(q)
                    return q, audio

                eval_result, (next_question, next_audio) = await asyncio.gather(
                    self.interview.evaluate_answer(transcript),
                    _question_and_tts(),
                )
        except InputGuardrailTripwireTriggered:
            print(f"[{self.session_id}] Guardrail triggered — off-topic or unsafe response")
            await self.speak(
                "I noticed that response doesn't seem related to Angular. "
                "Please try to answer with technical details about the topic."
            )
            return

        print(f"[{self.session_id}] Evaluation: {eval_result.evaluation} ({eval_result.score}/10)")

        # Send enriched evaluation to frontend
        if self.websocket:
            await self.websocket.send_json({
                "type": "evaluation",
                "text": eval_result.evaluation,
                "score": eval_result.score,
                "feedback": eval_result.feedback,
            })

        self.interview.question_count += 1

        if is_last_question:
            self.interview.is_complete = True
            print(f"[{self.session_id}] Interview completed — generating report")

            report = await self.interview.generate_report()

            if self.websocket:
                await self.websocket.send_json({
                    "type": "report",
                    "overall_score": report.overall_score,
                    "strengths": report.strengths,
                    "areas_to_improve": report.areas_to_improve,
                })

            await self.speak(report.spoken_feedback)

            if self.websocket:
                await self.websocket.send_json({
                    "type": "complete",
                    "message": "Interview completed!"
                })
            return

        # Speak the already-fetched next question (audio pre-generated during evaluation)
        print(f"[{self.session_id}] AI: {next_question}")
        await self.speak(next_question, audio_data=next_audio)

    async def handle_speech_activity(self):
        """Handle speech activity detected via RMS energy — resets silence timer."""
        if self.is_ai_speaking or self.speech_cooldown or self.interview.is_complete:
            return
        self._no_response_attempts = 0  # user is speaking, reset the no-response counter
        self._reset_silence_timeout()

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
        samples = np.zeros((480,), dtype=np.int16)  # 10ms at 48kHz
        frame = AudioFrame.from_ndarray(samples, format='s16', layout='mono')
        frame.sample_rate = self.sample_rate
        frame.pts = getattr(self, '_timestamp', 0)
        self._timestamp = getattr(self, '_timestamp', 0) + 480
        return frame
