import { Component, ElementRef, OnInit, ViewChild, OnDestroy, signal } from '@angular/core';
import { ButtonModule } from 'primeng/button';
import { Core } from '../../services/core';
import { CommonModule } from '@angular/common';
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

  public localStream: MediaStream | null = null;
  
  public interviewActive = signal<boolean>(false);
  public aiVideoActive = signal<boolean>(false);
  public isAiSpeaking = signal<boolean>(false);
  public connectionStatus = signal<string>('Ready to start');
  public statusColor = signal<'info' | 'success' | 'danger' | 'warn' | 'secondary' | 'contrast'>('info');
  
  constructor(private core: Core) {}

  /**
   * Update connection status and color
   */
  private updateStatus(
    message: string, 
    color: 'info' | 'success' | 'danger' | 'warn' | 'secondary' | 'contrast',
    error?: any
  ) {
    if (error) {
      console.error(message, error);
    }
    this.connectionStatus.set(message);
    this.statusColor.set(color);
  }

  async ngOnInit() {
    try {
      // Request audio with specific constraints for better STT compatibility
      this.localStream = await navigator.mediaDevices.getUserMedia({ 
        video: true, 
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          sampleRate: 48000,  // Standard WebRTC sample rate
          channelCount: 1     // Mono audio for STT
        } 
      });
    } catch (err) {
      this.updateStatus("Camera Error", 'danger', err);
    }
  }

  /**
   * Initiates the WebRTC handshake with Python FastAPI
   */
  async startInterview() {
    this.interviewActive.set(true);
    this.updateStatus('Connecting to AI...', 'warn');

    if (!this.localStream) {
      this.updateStatus('Stream Error', 'danger', 'Local stream not available');
      this.interviewActive.set(false);
      return;
    }

    try {
      // Initialize peer connection
      this.core.initializePeerConnection(this.localStream);

      // Create offer
      const offer = await this.core.createOffer();
      if (!offer) {
        throw new Error('Failed to create offer');
      }

      // Send offer to server and handle answer
      this.core.sendOfferToServer(offer).subscribe({
        next: async (answer) => {
          await this.core.setRemoteDescription(answer);
          
          this.updateStatus('Live - Interview in Progress', 'success');
          console.log("Handshake Complete!");
        },
        error: (err) => {
          this.endInterview();
          this.updateStatus('Connection Failed', 'danger', err);
        }
      });
    } catch (err) {
      this.endInterview();
      this.updateStatus('Connection Failed', 'danger', err);
    }
  }

  /**
   * Clean up the connection and stop the tracks
   */
  endInterview() {
    this.interviewActive.set(false);
    this.aiVideoActive.set(false);
    this.updateStatus('Session Ended', 'info');

    this.core.closePeerConnection();
    this.localStream?.getTracks().forEach(t => t.stop());
  }

  ngOnDestroy() {
    this.endInterview();
  }
}