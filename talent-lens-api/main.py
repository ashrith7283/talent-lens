from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from aiortc import RTCPeerConnection, RTCSessionDescription, MediaStreamTrack
import asyncio
import os
import av  # Crucial for resampling
from dotenv import load_dotenv
from deepgram import DeepgramClient, LiveOptions
from deepgram.clients.live.v1 import LiveTranscriptionEvents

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
    dg_client = DeepgramClient(api_key=DEEPGRAM_API_KEY)
    
    # Standard v3 syntax for Live connection
    dg_connection = dg_client.listen.live.v("1")
    
    try:
        options = LiveOptions(
            model="nova-2",
            language="en-US",
            smart_format=True,
            # We'll force 16kHz Mono S16 for the best performance
            encoding="linear16",
            channels=1,
            sample_rate=16000,
            interim_results=True,  # Set to True to see text as you speak
        )

        # 3. Enhanced Transcript Event Handler
        def on_message(self, result, **kwargs):
            sentence = result.channel.alternatives[0].transcript
            if not sentence:
                return
            
            # Deepgram sends interim results (is_final=False) and final results (is_final=True)
            if result.is_final:
                print(f"User (Final): {sentence}")

        dg_connection.on(LiveTranscriptionEvents.Transcript, on_message)

        if not dg_connection.start(options):
            print("Failed to start Deepgram connection")
            return

        # Setup Resampler: Convert whatever WebRTC gives us to 16kHz Mono S16
        # WebRTC typically sends 48kHz stereo, we convert to 16kHz mono
        resampler = None

        while True:
            # Get frame from WebRTC
            frame = await track.recv()
            
            # Initialize resampler on first frame (to get correct input format)
            if resampler is None:
                resampler = av.AudioResampler(
                    format='s16',
                    layout='mono',
                    rate=16000
                )
                print(f"Audio input: {frame.sample_rate}Hz, {frame.layout.name}, format={frame.format.name}")
            
            # Resample frame to the format Deepgram expects
            resampled_frames = resampler.resample(frame)
            
            for f in resampled_frames:
                # Send the raw 16-bit PCM bytes
                audio_bytes = f.to_ndarray().tobytes()
                dg_connection.send(audio_bytes)

    except Exception as e:
        print(f"Deepgram Error: {e}")
    finally:
        if dg_connection:
            dg_connection.finish()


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
