import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, Subject } from 'rxjs';
import { environment } from '../../../environments/environment';
import { v4 as uuidv4 } from 'uuid';

export interface InterviewMessage {
  type: 'audio' | 'transcript' | 'evaluation' | 'report' | 'complete';
  text?: string;
  audio?: string;
  speaker?: string;
  message?: string;
  format?: string;
  sampleRate?: number;
  channels?: number;
  // evaluation additions
  score?: number;
  feedback?: string;
  // report fields
  overall_score?: number;
  strengths?: string[];
  areas_to_improve?: string[];
}

@Injectable({
  providedIn: 'root',
})
export class Core {
  private pc: RTCPeerConnection | null = null;
  private ws: WebSocket | null = null;
  private readonly WEBRTC_SERVER_URL = 'http://localhost:8001';
  private readonly WS_SERVER_URL = 'ws://localhost:8001';
  private sessionId: string | null = null;
  private audioContext: AudioContext | null = null;
  private localStream: MediaStream | null = null;  // Store reference to local stream

  // Observable for interview messages
  public messages$ = new Subject<InterviewMessage>();
  public isAiSpeaking$ = new Subject<boolean>();

  constructor(private http: HttpClient) {}

  getSample(): Observable<any> {
    return this.http.get(`${environment.apiUrl}sample`);
  }

  /**
   * Initialize WebRTC peer connection
   */
  initializePeerConnection(localStream: MediaStream): RTCPeerConnection {
    this.localStream = localStream;  // Store reference
    
    this.pc = new RTCPeerConnection({
      iceServers: [{ urls: 'stun:stun.l.google.com:19302' }]
    });

    localStream.getTracks().forEach(track => {
      this.pc!.addTrack(track, localStream);
    });

    // Mute any incoming remote audio track to prevent echo.
    // AI audio is delivered via WebSocket, so the WebRTC remote track
    // (silent placeholder from backend) should never play through speakers.
    this.pc.ontrack = (event: RTCTrackEvent) => {
      if (event.track.kind === 'audio') {
        event.track.enabled = false;
      }
    };

    return this.pc;
  }

  /**
   * Create WebRTC offer and wait for ICE gathering to complete
   */
  async createOffer(): Promise<RTCSessionDescriptionInit | null> {
    if (!this.pc) {
      console.error('Peer connection not initialized');
      return null;
    }

    const offer = await this.pc.createOffer();
    await this.pc.setLocalDescription(offer);

    // Wait for ICE gathering to complete
    await new Promise<void>((resolve) => {
      if (this.pc!.iceGatheringState === 'complete') {
        resolve();
      } else {
        const checkState = () => {
          if (this.pc!.iceGatheringState === 'complete') {
            this.pc!.removeEventListener('icegatheringstatechange', checkState);
            resolve();
          }
        };
        this.pc!.addEventListener('icegatheringstatechange', checkState);
      }
    });

    return this.pc.localDescription;
  }

  /**
   * Set remote description from server answer
   */
  async setRemoteDescription(answer: RTCSessionDescriptionInit): Promise<void> {
    if (!this.pc) {
      console.error('Peer connection not initialized');
      return;
    }

    const remoteDesc = new RTCSessionDescription(answer);
    await this.pc.setRemoteDescription(remoteDesc);
  }

  /**
   * Mute/unmute the microphone
   */
  private setMicrophoneMuted(muted: boolean): void {
    if (this.localStream) {
      const audioTracks = this.localStream.getAudioTracks();
      audioTracks.forEach(track => {
        track.enabled = !muted;
      });
      console.log(`Microphone ${muted ? 'muted' : 'unmuted'}`);
    }
  }

  /**
   * Connect WebSocket for audio/message communication
   */
  private connectWebSocket(sessionId: string): void {
    this.ws = new WebSocket(`${this.WS_SERVER_URL}/ws/${sessionId}`);
    
    this.ws.onopen = () => {
      console.log('WebSocket connected');
    };

    this.ws.onmessage = async (event) => {
      const data: InterviewMessage = JSON.parse(event.data);
      console.log('Received message:', data.type);
      
      this.messages$.next(data);

      if (data.type === 'audio' && data.audio) {
        // Mute mic before playing AI audio
        this.setMicrophoneMuted(true);
        this.isAiSpeaking$.next(true);

        try {
          await this.playAudio(data.audio, data.sampleRate || 24000);
          // Wait a moment for any echo to dissipate
          await new Promise(resolve => setTimeout(resolve, 150));
        } catch (err) {
          console.error('Audio playback failed:', err);
        } finally {
          // Always unmute mic, even if playback fails
          this.setMicrophoneMuted(false);
          this.isAiSpeaking$.next(false);
        }
      }
    };

    this.ws.onerror = (error) => {
      console.error('WebSocket error:', error);
    };

    this.ws.onclose = () => {
      console.log('WebSocket closed');
    };
  }

  /**
   * Start the interview (send command to server)
   */
  startInterview(): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'start_interview' }));
      console.log('Sent start interview command');
    } else {
      console.error('WebSocket not connected');
    }
  }

  waitForWebSocket(timeoutMs = 3000): Promise<void> {
    return new Promise((resolve, reject) => {
      if (this.ws?.readyState === WebSocket.OPEN) { resolve(); return; }
      const deadline = Date.now() + timeoutMs;
      const check = () => {
        if (this.ws?.readyState === WebSocket.OPEN) { resolve(); }
        else if (Date.now() >= deadline) { reject(new Error('WebSocket timeout')); }
        else { setTimeout(check, 20); }
      };
      check();
    });
  }

  /**
   * Pre-warm the AudioContext during a user gesture so it is running before
   * the first audio chunk arrives. Call this from a button-click handler.
   */
  async prewarmAudio(): Promise<void> {
    if (!this.audioContext) {
      this.audioContext = new AudioContext({ sampleRate: 24000 });
    }
    if (this.audioContext.state !== 'running') {
      await this.audioContext.resume();
    }
  }

  /**
   * Play base64 encoded PCM audio
   */
  private async playAudio(base64Audio: string, sampleRate: number): Promise<void> {
    if (!this.audioContext) {
      this.audioContext = new AudioContext({ sampleRate });
    }

    // Ensure AudioContext is running (may have been suspended by browser policy)
    if (this.audioContext.state !== 'running') {
      await this.audioContext.resume();
    }

    // Decode base64 → Uint8Array efficiently
    const binaryString = atob(base64Audio);
    const bytes = Uint8Array.from(binaryString, c => c.charCodeAt(0));

    // Convert 16-bit PCM → Float32
    const int16Array = new Int16Array(bytes.buffer);
    const float32Array = new Float32Array(int16Array.length);
    for (let i = 0; i < int16Array.length; i++) {
      float32Array[i] = int16Array[i] / 32768.0;
    }

    // Create AudioBuffer and schedule immediate playback
    const audioBuffer = this.audioContext.createBuffer(1, float32Array.length, sampleRate);
    audioBuffer.getChannelData(0).set(float32Array);

    const source = this.audioContext.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(this.audioContext.destination);

    return new Promise((resolve) => {
      source.onended = () => resolve();
      source.start(0); // start at the earliest possible time
    });
  }

  /**
   * Close peer connection
   */
  closePeerConnection(): void {
    if (this.pc) {
      this.pc.close();
      this.pc = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    if (this.audioContext) {
      this.audioContext.close();
      this.audioContext = null;
    }
  }

  /**
   * Get current peer connection
   */
  getPeerConnection(): RTCPeerConnection | null {
    return this.pc;
  }

  /**
   * Create peer connection and send offer to server
   */
  async createPeerConnection(stream: MediaStream): Promise<RTCSessionDescription> {
    // Generate session ID before creating offer
    this.sessionId = uuidv4();
    
    this.initializePeerConnection(stream);

    const offer = await this.createOffer();

    if (!this.pc || !this.pc.localDescription) {
      throw new Error('Peer connection not initialized');
    }

    const response = await fetch(`${this.WEBRTC_SERVER_URL}/offer`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sdp: this.pc.localDescription.sdp,
        type: this.pc.localDescription.type,
        sessionId: this.sessionId,  // Include sessionId in request
      }),
    });

    const answer = await response.json();

    // Connect WebSocket for audio communication
    if (this.sessionId) {
      this.connectWebSocket(this.sessionId);
    }

    await this.setRemoteDescription(answer);

    return answer;
  }

  /**
   * End the interview and close connections
   */
  async endInterview(): Promise<void> {
    if (this.sessionId) {
      await fetch(`${this.WEBRTC_SERVER_URL}/end-interview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sessionId: this.sessionId }),
      });
      this.sessionId = null;
    }
    this.closePeerConnection();
  }
}
