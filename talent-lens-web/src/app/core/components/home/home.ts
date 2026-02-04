import { Component, ElementRef, OnInit, ViewChild, OnDestroy, signal } from '@angular/core';
import { ButtonModule } from 'primeng/button';
import { Core } from '../../services/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { CardModule } from 'primeng/card';
import { TagModule } from 'primeng/tag';
import { BadgeModule } from 'primeng/badge';

@Component({
  selector: 'app-home',
  standalone: true,
  imports: [ButtonModule, CommonModule, CardModule, TagModule, BadgeModule],
  templateUrl: './home.html',
  styleUrls: ['./home.scss'],
})
export class Home implements OnInit, OnDestroy {
  @ViewChild('localVideo') localVideo!: ElementRef;

  private pc: RTCPeerConnection | null = null;
  public localStream: MediaStream | null = null;
  
  // State Variables as Signals
  public interviewActive = signal<boolean>(false);
  public aiVideoActive = signal<boolean>(false);
  public isAiSpeaking = signal<boolean>(false);
  public connectionStatus = signal<string>('Ready to start');
  public statusColor = signal<'info' | 'success' | 'danger' | 'warn' | 'secondary' | 'contrast'>('info');
  
  constructor(private core: Core, private http: HttpClient) {}

  async ngOnInit() {
    try {
      this.localStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
    } catch (err) {
      console.error("Could not access camera", err);
      this.connectionStatus.set("Camera Error");
      this.statusColor.set('danger');
    }
  }

  /**
   * Initiates the WebRTC handshake with Python FastAPI
   */
  async startInterview() {
    this.interviewActive.set(true);
    this.connectionStatus.set('Connecting to AI...');
    this.statusColor.set('warn');

    this.pc = new RTCPeerConnection({
      iceServers: [{ urls: 'stun:stun.l.google.com:19302' }]
    });

    if (this.localStream) {
      this.localStream.getTracks().forEach(track => {
        this.pc!.addTrack(track, this.localStream!);
      });
    }

    const offer = await this.pc.createOffer();
    await this.pc.setLocalDescription(offer);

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

    this.http.post<any>('http://localhost:8000/offer', {
      sdp: this.pc.localDescription?.sdp,
      type: this.pc.localDescription?.type
    }).subscribe({
      next: async (answer) => {
        const remoteDesc = new RTCSessionDescription(answer);
        await this.pc!.setRemoteDescription(remoteDesc);
        
        this.connectionStatus.set('Live - Interview in Progress');
        this.statusColor.set('success');
        console.log("Handshake Complete!");
      },
      error: (err) => {
        console.error("Handshake failed", err);
        this.endInterview();
        this.connectionStatus.set('Connection Failed');
        this.statusColor.set('danger');
      }
    });
  }

  /**
   * Clean up the connection and stop the tracks
   */
  endInterview() {
    this.interviewActive.set(false);
    this.aiVideoActive.set(false);
    this.connectionStatus.set('Session Ended');
    this.statusColor.set('info');

    if (this.pc) {
      this.pc.close();
      this.pc = null;
    }
    
    this.localStream?.getTracks().forEach(t => t.stop());
  }

  ngOnDestroy() {
    this.endInterview();
  }
}