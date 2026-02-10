"""Main FastAPI application entry point."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from routes.webrtc import router as webrtc_router
from routes.websocket import router as websocket_router

# Load environment variables
load_dotenv()

app = FastAPI(title="Talent Lens API", version="1.0.0")

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(webrtc_router)
app.include_router(websocket_router)


@app.on_event("startup")
async def startup_event():
    """Application startup event."""
    print("🚀 Talent Lens API started successfully")


@app.get("/")
async def root():
    """Health check endpoint."""
    return {"status": "ok", "message": "Talent Lens API is running"}
