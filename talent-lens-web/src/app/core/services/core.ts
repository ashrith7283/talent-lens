import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';

@Injectable({
  providedIn: 'root',
})
export class Core {
  private pc: RTCPeerConnection | null = null;
  private readonly WEBRTC_SERVER_URL = 'http://localhost:8000';

  constructor(private http: HttpClient) {}

  getSample(): Observable<any> {
    return this.http.get(`${environment.apiUrl}sample`);
  }

  /**
   * Initialize WebRTC peer connection
   */
  initializePeerConnection(localStream: MediaStream): RTCPeerConnection {
    this.pc = new RTCPeerConnection({
      iceServers: [{ urls: 'stun:stun.l.google.com:19302' }]
    });

    localStream.getTracks().forEach(track => {
      this.pc!.addTrack(track, localStream);
    });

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
   * Send offer to server and get answer
   */
  sendOfferToServer(offer: RTCSessionDescriptionInit): Observable<RTCSessionDescriptionInit> {
    return this.http.post<RTCSessionDescriptionInit>(`${this.WEBRTC_SERVER_URL}/offer`, {
      sdp: offer.sdp,
      type: offer.type
    });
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
   * Close peer connection
   */
  closePeerConnection(): void {
    if (this.pc) {
      this.pc.close();
      this.pc = null;
    }
  }

  /**
   * Get current peer connection
   */
  getPeerConnection(): RTCPeerConnection | null {
    return this.pc;
  }
}
