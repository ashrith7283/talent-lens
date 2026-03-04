"""Transcription service for handling audio transcription with OpenAI."""
import os
import io
import wave
import asyncio
import re
from typing import Callable, Awaitable
from dotenv import load_dotenv
from openai import AsyncOpenAI
from aiortc import MediaStreamTrack
import av
import numpy as np

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")


class TranscriptionService:
    """Handles near real-time audio transcription using OpenAI."""
    
    def __init__(self, session_id: str, on_transcript: Callable[[str], Awaitable[None]]):
        self.session_id = session_id
        self.on_transcript = on_transcript
        self.client = AsyncOpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
        self.is_connected = False
        self.loop = None
        self.current_transcript = ""
        self.sample_rate = 16000
        self.bytes_per_second = self.sample_rate * 2
        self.chunk_seconds = 2.4
        self.chunk_size = int(self.bytes_per_second * self.chunk_seconds)
        self.audio_buffer = bytearray()
        self.chunk_queue: asyncio.Queue[bytes] = asyncio.Queue()
        self.worker_task: asyncio.Task | None = None
        self.min_chunk_seconds = 1.2
        self.min_chunk_size = int(self.bytes_per_second * self.min_chunk_seconds)
        self.min_rms = 180.0
        self.non_latin_pattern = re.compile(r"[\u0400-\u04FF\u0600-\u06FF\u0900-\u097F\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF]")
        
    async def connect(self):
        """Initialize OpenAI transcription session resources."""
        try:
            if not self.client:
                print(f"[{self.session_id}] Missing OPENAI_API_KEY")
                return False

            self.loop = asyncio.get_event_loop()
            self.is_connected = True
            self.worker_task = asyncio.create_task(self._transcription_worker())
            return True
                
        except Exception as e:
            print(f"[{self.session_id}] Error initializing OpenAI transcription: {e}")
            return False

    async def _transcription_worker(self):
        """Consume audio chunks and transcribe them with OpenAI."""
        while self.is_connected:
            chunk = await self.chunk_queue.get()
            if not chunk:
                continue

            try:
                text = await self._transcribe_chunk(chunk)
                if not text:
                    continue

                clean_text = text.strip()
                if not clean_text:
                    continue

                if not self._is_english_text(clean_text):
                    continue

                self.current_transcript += clean_text + " "
                await self.on_transcript(clean_text)
            except Exception as e:
                print(f"[{self.session_id}] OpenAI transcription error: {e}")

    async def _transcribe_chunk(self, pcm_chunk: bytes) -> str:
        """Transcribe a PCM16 mono chunk by wrapping it in WAV."""
        if not self.client:
            return ""

        wav_buffer = io.BytesIO()
        with wave.open(wav_buffer, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(self.sample_rate)
            wav_file.writeframes(pcm_chunk)

        wav_buffer.seek(0)

        response = await self.client.audio.transcriptions.create(
            model="gpt-4o-mini-transcribe",
            file=("chunk.wav", wav_buffer.read(), "audio/wav"),
            language="en",
            prompt="Transcribe spoken English only. This is a technical interview about Angular, RxJS, Signals, and Change Detection.",
        )

        return getattr(response, "text", "") or ""
    
    async def start_transcription(self, track: MediaStreamTrack):
        """Start processing audio from the media track."""
        # Connect to OpenAI transcription worker
        connected = await self.connect()
        if not connected:
            print(f"[{self.session_id}] Unable to connect to OpenAI transcription")
            return
        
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
                
                resampled_frames = resampler.resample(frame)
                if not isinstance(resampled_frames, list):
                    resampled_frames = [resampled_frames]
                
                for f in resampled_frames:
                    audio_bytes = f.to_ndarray().tobytes()
                    self.send_audio(audio_bytes)

        except Exception as e:
            print(f"[{self.session_id}] Transcription Error: {e}")
        finally:
            await self.disconnect()
    
    def send_audio(self, audio_data: bytes):
        """Buffer and queue audio data for OpenAI transcription."""
        if not self.is_connected:
            return

        self.audio_buffer.extend(audio_data)

        while len(self.audio_buffer) >= self.chunk_size:
            chunk = bytes(self.audio_buffer[:self.chunk_size])
            del self.audio_buffer[:self.chunk_size]
            if self._is_speech_chunk(chunk):
                self.chunk_queue.put_nowait(chunk)

    def _is_speech_chunk(self, pcm_chunk: bytes) -> bool:
        """Return True for chunks that likely contain speech rather than noise/silence."""
        if len(pcm_chunk) < self.min_chunk_size:
            return False

        samples = np.frombuffer(pcm_chunk, dtype=np.int16).astype(np.float32)
        if samples.size == 0:
            return False

        rms = float(np.sqrt(np.mean(np.square(samples))))
        return rms >= self.min_rms

    def _is_english_text(self, text: str) -> bool:
        """Basic guard to reject clearly non-English script output."""
        if self.non_latin_pattern.search(text):
            return False

        latin_letters = sum(1 for ch in text if ch.isalpha() and ("a" <= ch.lower() <= "z"))
        all_letters = sum(1 for ch in text if ch.isalpha())

        if all_letters == 0:
            return True

        return (latin_letters / all_letters) >= 0.8
    
    def get_buffered_transcript(self) -> str:
        """Get the buffered transcript and reset it."""
        transcript = self.current_transcript.strip()
        self.current_transcript = ""
        return transcript
    
    async def disconnect(self):
        """Close the OpenAI transcription session."""
        self.is_connected = False

        if self.audio_buffer:
            remaining = bytes(self.audio_buffer)
            if self._is_speech_chunk(remaining):
                self.chunk_queue.put_nowait(remaining)
            self.audio_buffer.clear()

        if self.worker_task:
            try:
                await asyncio.wait_for(self.worker_task, timeout=5)
            except Exception:
                self.worker_task.cancel()
