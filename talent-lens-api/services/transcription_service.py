"""Transcription service for handling audio transcription with Deepgram."""
import os
import io
import struct
import re
from typing import Callable, Awaitable
from dotenv import load_dotenv
from deepgram import DeepgramClient, PrerecordedOptions
from aiortc import MediaStreamTrack
import av
import numpy as np

load_dotenv()

DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")

SAMPLE_RATE = 16000
RMS_THRESHOLD = 500
MIN_AUDIO_SECONDS = 0.5


class TranscriptionService:
    """Handles audio buffering and batch transcription using Deepgram."""

    def __init__(self, session_id: str, on_speech_activity: Callable[[], Awaitable[None]]):
        self.session_id = session_id
        self.on_speech_activity = on_speech_activity
        self.client = DeepgramClient(DEEPGRAM_API_KEY) if DEEPGRAM_API_KEY else None
        self.audio_buffer: list[bytes] = []
        self._frame_count = 0
        self.non_latin_pattern = re.compile(
            r"[\u0400-\u04FF\u0600-\u06FF\u0900-\u097F\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF]"
        )

    async def start_transcription(self, track: MediaStreamTrack):
        """Start processing audio from the media track — buffer frames and detect speech via RMS."""
        if not self.client:
            print(f"[{self.session_id}] Missing DEEPGRAM_API_KEY")
            return

        resampler = None

        try:
            while True:
                frame = await track.recv()

                if resampler is None:
                    resampler = av.AudioResampler(
                        format="s16",
                        layout="mono",
                        rate=SAMPLE_RATE,
                    )

                resampled_frames = resampler.resample(frame)
                if not isinstance(resampled_frames, list):
                    resampled_frames = [resampled_frames]

                for f in resampled_frames:
                    samples = f.to_ndarray().flatten()
                    audio_bytes = samples.tobytes()
                    self.audio_buffer.append(audio_bytes)

                    # RMS-based voice activity detection
                    rms = np.sqrt(np.mean(samples.astype(np.float64) ** 2))
                    self._frame_count += 1
                    if self._frame_count % 100 == 0:
                        print(f"[{self.session_id}] RMS={rms:.0f} buf={len(self.audio_buffer)} frames")
                    if rms > RMS_THRESHOLD:
                        await self.on_speech_activity()

        except Exception as e:
            print(f"[{self.session_id}] Transcription loop ended: {e}")

    async def transcribe_buffered(self) -> str:
        """Send the buffered audio to Deepgram's batch API and return the transcript."""
        if not self.client:
            print(f"[{self.session_id}] transcribe_buffered: no Deepgram client")
            return ""

        # Grab and clear buffer atomically
        chunks = self.audio_buffer
        self.audio_buffer = []

        print(f"[{self.session_id}] transcribe_buffered: {len(chunks)} chunks in buffer")

        if not chunks:
            return ""

        pcm_data = b"".join(chunks)

        # Skip if audio is too short
        duration = len(pcm_data) / (SAMPLE_RATE * 2)  # 2 bytes per sample (s16)
        print(f"[{self.session_id}] transcribe_buffered: audio duration = {duration:.2f}s")
        if duration < MIN_AUDIO_SECONDS:
            print(f"[{self.session_id}] Audio too short ({duration:.2f}s), skipping transcription")
            return ""

        wav_buffer = self._build_wav_buffer(pcm_data)
        print(f"[{self.session_id}] Sending {duration:.1f}s of audio to Deepgram batch API")

        try:
            options = PrerecordedOptions(
                model="nova-2",
                language="en-US",
                smart_format=True,
                punctuate=True,
            )

            response = await self.client.listen.asyncrest.v("1").transcribe_file(
                {"buffer": wav_buffer, "mimetype": "audio/wav"},
                options,
            )

            transcript = response.results.channels[0].alternatives[0].transcript
            clean_text = transcript.strip() if transcript else ""

            if clean_text and not self._is_english_text(clean_text):
                print(f"[{self.session_id}] Rejected non-English transcript: {clean_text}")
                return ""

            print(f"[{self.session_id}] Batch transcript: {clean_text}")
            return clean_text

        except Exception as e:
            print(f"[{self.session_id}] Deepgram batch transcription error: {e}")
            return ""

    def _build_wav_buffer(self, pcm_data: bytes) -> bytes:
        """Wrap raw PCM data in a WAV header."""
        buf = io.BytesIO()
        num_channels = 1
        sample_width = 2  # 16-bit
        data_size = len(pcm_data)
        # WAV header
        buf.write(b"RIFF")
        buf.write(struct.pack("<I", 36 + data_size))
        buf.write(b"WAVE")
        buf.write(b"fmt ")
        buf.write(struct.pack("<I", 16))  # chunk size
        buf.write(struct.pack("<H", 1))   # PCM format
        buf.write(struct.pack("<H", num_channels))
        buf.write(struct.pack("<I", SAMPLE_RATE))
        buf.write(struct.pack("<I", SAMPLE_RATE * num_channels * sample_width))
        buf.write(struct.pack("<H", num_channels * sample_width))
        buf.write(struct.pack("<H", sample_width * 8))
        buf.write(b"data")
        buf.write(struct.pack("<I", data_size))
        buf.write(pcm_data)
        return buf.getvalue()

    def clear_buffer(self):
        """Clear the audio buffer (e.g., when AI is speaking to discard echo)."""
        if self.audio_buffer:
            print(f"[{self.session_id}] clear_buffer: discarding {len(self.audio_buffer)} chunks")
        self.audio_buffer = []

    def _is_english_text(self, text: str) -> bool:
        """Basic guard to reject clearly non-English script output."""
        if self.non_latin_pattern.search(text):
            return False

        latin_letters = sum(1 for ch in text if ch.isalpha() and "a" <= ch.lower() <= "z")
        all_letters = sum(1 for ch in text if ch.isalpha())

        if all_letters == 0:
            return True

        return (latin_letters / all_letters) >= 0.8
