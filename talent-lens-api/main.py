from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from aiortc import RTCPeerConnection, RTCSessionDescription, MediaStreamTrack
import asyncio
import os
import numpy as np
from dotenv import load_dotenv
from deepgram import DeepgramClient
from deepgram.core.events import EventType

# Load environment variables
load_dotenv()

app = FastAPI()


# IMPORTANT: Allow Angular (usually localhost:4200) to talk to Python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_methods=["*"],
    allow_headers=["*"],
)

# Store connections for the session (optional for simple prototype)
pcs = set()

# Initialize Deepgram
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")

async def transcribe_audio(track):
    # 1. Initialize the client
    dg_client = DeepgramClient(api_key=DEEPGRAM_API_KEY)

    try:
        # 2. Setup the connection using v1.connect()
        with dg_client.listen.v1.connect(
            model="nova-2",
            language="en-US",
            smart_format=True,
            encoding="linear16",  # Common for raw PCM
            sample_rate=48000,    # WebRTC standard
            channels=1,           # Mono audio
        ) as connection:
            
            # 3. Define the message handler
            def on_message(result):
                channel = getattr(result, "channel", None)
                if channel and hasattr(channel, "alternatives"):
                    transcript = channel.alternatives[0].transcript
                    if transcript:
                        print(f"User: {transcript}")

            def on_error(error):
                print(f"Deepgram Error Event: {error}")

            # Register the event handlers
            connection.on(EventType.MESSAGE, on_message)
            connection.on(EventType.ERROR, on_error)

            # 4. Start listening
            connection.start_listening()

            # 5. Stream audio frames
            while True:
                frame = await track.recv()
                # Convert to 16-bit PCM (Linear16) for Deepgram
                # Get numpy array and ensure it's in the right format
                audio_array = frame.to_ndarray()
                
                # Flatten to mono if stereo (take first channel)
                if len(audio_array.shape) > 1:
                    audio_array = audio_array[0]
                
                # Convert float32 to int16 for linear16 encoding
                audio_data = (audio_array * 32767).astype(np.int16).tobytes()
                
                # Send to Deepgram
                connection.send_media(audio_data)

    except Exception as e:
        print(f"Deepgram Error: {e}")


@app.post("/offer")
async def receive_offer(request: Request):
    params = await request.json()
    offer = RTCSessionDescription(sdp=params["sdp"], type=params["type"])

    pc = RTCPeerConnection()
    pcs.add(pc)

    @pc.on("connectionstatechange")
    async def on_connectionstatechange():
        print(f"Connection state is {pc.connectionState}")
        if pc.connectionState == "failed":
            await pc.close()
            pcs.discard(pc)

    @pc.on("track")
    def on_track(track):
        print(f"Received {track.kind} track from the user")
        if track.kind == "audio":
            # Start the background task for STT
            asyncio.ensure_future(transcribe_audio(track)) 

    # Handle the offer and create an answer
    await pc.setRemoteDescription(offer)
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)

    return {
        "sdp": pc.localDescription.sdp,
        "type": pc.localDescription.type
    }
