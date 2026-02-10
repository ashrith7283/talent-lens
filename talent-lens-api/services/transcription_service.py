"""Transcription service for handling audio transcription with Deepgram."""
import os
import asyncio
from typing import Callable, Awaitable
from dotenv import load_dotenv
from deepgram import (
    DeepgramClient,
    DeepgramClientOptions,
    LiveTranscriptionEvents,
    LiveOptions,
)
from aiortc import MediaStreamTrack
import av

load_dotenv()

DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")


class TranscriptionService:
    """Handles real-time audio transcription using Deepgram."""
    
    def __init__(self, session_id: str, on_transcript: Callable[[str], Awaitable[None]]):
        self.session_id = session_id
        self.on_transcript = on_transcript
        self.deepgram_client = None
        self.dg_connection = None
        self.is_connected = False
        self.loop = None  # Store event loop reference
        self.current_transcript = ""  # Buffer for collecting full response
        self.final_transcript_lock = asyncio.Lock()  # Thread-safe lock for transcript
        
    async def connect(self):
        """Establish connection to Deepgram."""
        try:
            # Store the current event loop
            self.loop = asyncio.get_event_loop()
            
            config = DeepgramClientOptions(options={"keepalive": "true"})
            self.deepgram_client = DeepgramClient(DEEPGRAM_API_KEY, config)
            
            self.dg_connection = self.deepgram_client.listen.live.v("1")
            
            # Event handlers - note: first param is the connection object (self)
            def on_message(self_conn, result, **kwargs):
                """Handle transcription results."""
                sentence = result.channel.alternatives[0].transcript
                if not sentence:
                    return
                
                if result.is_final:
                    # Append to buffer for final transcript
                    self.current_transcript += sentence + " "
                    print(f"[{self.session_id}] [Final]: {sentence}")
                else:
                    print(f"[{self.session_id}] [Partial]: {sentence}")

            def on_error(self_conn, error, **kwargs):
                """Handle errors."""
                print(f"[{self.session_id}] Deepgram Error: {error}")

            def on_open(self_conn, open, **kwargs):
                """Handle connection open."""
                print(f"[{self.session_id}] Deepgram connection opened")
                self.is_connected = True

            def on_close(self_conn, close, **kwargs):
                """Handle connection close."""
                print(f"[{self.session_id}] Deepgram connection closed")
                self.is_connected = False

            # Register event handlers
            self.dg_connection.on(LiveTranscriptionEvents.Transcript, on_message)
            self.dg_connection.on(LiveTranscriptionEvents.Error, on_error)
            self.dg_connection.on(LiveTranscriptionEvents.Open, on_open)
            self.dg_connection.on(LiveTranscriptionEvents.Close, on_close)

            # Configure transcription options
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
            
            # Start the connection
            if not self.dg_connection.start(options):
                print(f"[{self.session_id}] Failed to start Deepgram connection")
                return False

            print(f"[{self.session_id}] Deepgram connection established")
            return True
                
        except Exception as e:
            print(f"[{self.session_id}] Error connecting to Deepgram: {e}")
            return False
    
    async def start_transcription(self, track: MediaStreamTrack):
        """Start processing audio from the media track."""
        print(f"[{self.session_id}] Starting transcription for audio track")
        
        # Connect to Deepgram
        await self.connect()
        
        resampler = None

        # Process audio frames
        try:
            while True:
                frame = await track.recv()
                
                # Initialize resampler on first frame
                if resampler is None:
                    resampler = av.AudioResampler(
                        format='s16',
                        layout='mono',
                        rate=16000
                    )
                    print(f"[{self.session_id}] Audio input: {frame.sample_rate}Hz, {frame.layout.name}, format={frame.format.name}")
                
                # Resample audio to 16kHz mono s16
                resampled_frames = resampler.resample(frame)
                
                # Send each resampled frame to Deepgram
                for f in resampled_frames:
                    audio_bytes = f.to_ndarray().tobytes()
                    self.send_audio(audio_bytes)

        except Exception as e:
            print(f"[{self.session_id}] Transcription Error: {e}")
        finally:
            await self.disconnect()
    
    def send_audio(self, audio_data: bytes):
        """Send audio data to Deepgram for transcription."""
        if self.is_connected and self.dg_connection:
            try:
                # send() is synchronous, not async
                self.dg_connection.send(audio_data)
            except Exception as e:
                print(f"[{self.session_id}] Error sending audio to Deepgram: {e}")
    
    def get_buffered_transcript(self) -> str:
        """Get the buffered transcript and reset it."""
        transcript = self.current_transcript.strip()
        self.current_transcript = ""
        return transcript
    
    async def disconnect(self):
        """Close the Deepgram connection."""
        if self.dg_connection:
            try:
                self.dg_connection.finish()
                self.is_connected = False
                print(f"[{self.session_id}] Deepgram disconnected")
            except Exception as e:
                print(f"[{self.session_id}] Error disconnecting from Deepgram: {e}")
