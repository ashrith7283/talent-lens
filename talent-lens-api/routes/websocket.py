"""WebSocket routes for real-time communication."""
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from services.session_manager import session_manager

router = APIRouter()


@router.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    """WebSocket endpoint for real-time audio and message communication."""
    await websocket.accept()
    session_manager.add_websocket(session_id, websocket)
    print(f"[{session_id}] WebSocket connected")
    
    # Don't start interview automatically - wait for explicit start command
    
    try:
        while True:
            try:
                data = await websocket.receive_json()
                print(f"[{session_id}] Received: {data}")

                # Handle start interview command
                if data.get("type") == "start_interview":
                    controller = session_manager.get_controller(session_id)
                    if controller:
                        await controller.start_interview()
            except WebSocketDisconnect:
                print(f"[{session_id}] WebSocket disconnected")
                break
            except ValueError as e:
                print(f"[{session_id}] Invalid JSON: {e}")
            except Exception as e:
                print(f"[{session_id}] WebSocket receive error: {e}")
                break
    except WebSocketDisconnect:
        print(f"[{session_id}] WebSocket disconnected")
    finally:
        session_manager.remove_websocket(session_id)
        print(f"[{session_id}] WebSocket cleaned up")
