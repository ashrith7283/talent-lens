"""WebRTC routes for handling peer connections."""
import asyncio
from fastapi import APIRouter, Request
from aiortc import RTCPeerConnection, RTCSessionDescription
from pydantic import BaseModel


from services.session_manager import session_manager

router = APIRouter()


class Offer(BaseModel):
    """WebRTC offer model."""
    sdp: str
    type: str
    sessionId: str


@router.post("/offer")
async def receive_offer(offer: Offer):
    """Handle WebRTC offer from client."""
    session_id = offer.sessionId
    print(f"[{session_id}] Received WebRTC offer")

    # Create peer connection
    pc = RTCPeerConnection()

    # Get or create interview controller with the peer connection
    controller = session_manager.get_controller(session_id)
    if not controller:
        controller = session_manager.create_session(session_id, pc)

    @pc.on("track")
    async def on_track(track):
        """Handle incoming media track."""
        print(f"[{session_id}] Received {track.kind} track")
        
        if track.kind == "audio":
            # Start transcription using the controller's service
            asyncio.ensure_future(controller.transcription_service.start_transcription(track))

    @pc.on("connectionstatechange")
    async def on_connectionstatechange():
        """Handle connection state changes."""
        print(f"[{session_id}] Connection state: {pc.connectionState}")
        if pc.connectionState == "failed" or pc.connectionState == "closed":
            await pc.close()
            await session_manager.cleanup_session(session_id)

    # Set remote description and create answer
    await pc.setRemoteDescription(
        RTCSessionDescription(sdp=offer.sdp, type=offer.type)
    )

    # Add audio track for AI responses
    audio_track = controller.create_audio_track()
    pc.addTrack(audio_track)

    # Create and set local description
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)

    return {
        "sdp": pc.localDescription.sdp,
        "type": pc.localDescription.type,
    }


@router.post("/end-interview")
async def end_interview(request: Request):
    """End an interview session."""
    params = await request.json()
    session_id = params.get("sessionId")
    
    if session_id:
        await session_manager.cleanup_session(session_id)
    
    return {"status": "ended"}
