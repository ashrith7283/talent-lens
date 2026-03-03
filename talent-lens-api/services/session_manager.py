"""Session manager for handling WebRTC and WebSocket connections."""
import asyncio
from aiortc import RTCPeerConnection
from fastapi import WebSocket
from controllers.interview_controller import InterviewController
from services.interview_service import remove_session


class SessionManager:
    """Manages all active sessions, connections, and controllers."""
    
    def __init__(self):
        self.pcs: dict[str, RTCPeerConnection] = {}
        self.websockets: dict[str, WebSocket] = {}
        self.controllers: dict[str, InterviewController] = {}
    
    def create_session(self, session_id: str, pc: RTCPeerConnection) -> InterviewController:
        """Create a new interview session."""
        self.pcs[session_id] = pc
        controller = InterviewController(session_id, pc)
        
        # Set the main event loop for async operations
        try:
            loop = asyncio.get_event_loop()
            controller.set_main_loop(loop)
        except RuntimeError:
            # If no event loop exists, get the running loop
            loop = asyncio.get_running_loop()
            controller.set_main_loop(loop)
        
        self.controllers[session_id] = controller
        return controller
    
    def add_websocket(self, session_id: str, websocket: WebSocket):
        """Add WebSocket connection to a session."""
        self.websockets[session_id] = websocket
        if session_id in self.controllers:
            self.controllers[session_id].set_websocket(websocket)

    def remove_websocket(self, session_id: str):
        """Remove WebSocket connection from a session."""
        if session_id in self.websockets:
            del self.websockets[session_id]

        controller = self.controllers.get(session_id)
        if controller:
            controller.set_websocket(None)
    
    def get_controller(self, session_id: str) -> InterviewController | None:
        """Get the controller for a session."""
        return self.controllers.get(session_id)
    
    def get_websocket(self, session_id: str) -> WebSocket | None:
        """Get the WebSocket for a session."""
        return self.websockets.get(session_id)
    
    async def cleanup_session(self, session_id: str):
        """Clean up all resources for a session."""
        if session_id in self.pcs:
            await self.pcs[session_id].close()
            del self.pcs[session_id]
        
        if session_id in self.controllers:
            del self.controllers[session_id]
        
        if session_id in self.websockets:
            del self.websockets[session_id]
        
        remove_session(session_id)
        print(f"[{session_id}] Session cleaned up")


# Global session manager instance
session_manager = SessionManager()
