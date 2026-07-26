import { Component, OnInit, OnDestroy, AfterViewInit, ViewChild, ElementRef, signal } from '@angular/core';
import { ButtonModule } from 'primeng/button';
import { CommonModule } from '@angular/common';
import { CardModule } from 'primeng/card';
import { TagModule } from 'primeng/tag';
import { BadgeModule } from 'primeng/badge';
import { Core, InterviewMessage } from '../../services/core';
import { Subscription } from 'rxjs';

@Component({
  selector: 'app-home',
  standalone: true,
  imports: [ButtonModule, CommonModule, CardModule, TagModule, BadgeModule],
  templateUrl: './home.html',
  styleUrls: ['./home.scss'],
})
export class Home implements OnInit, OnDestroy, AfterViewInit {
  @ViewChild('localVideo') localVideo!: ElementRef<HTMLVideoElement>;

  public localStream: MediaStream | null = null;

  //status indicators
  public connectionStatus = signal<string>('Ready to start');
  public statusColor = signal<'info' | 'success' | 'danger' | 'warn' | 'secondary' | 'contrast'>('info');
  
  public interviewActive = signal<boolean>(false);
  public aiVideoActive = signal<boolean>(false);
  public isAiSpeaking = signal<boolean>(false);

  public currentQuestion = signal<number>(0);
  public maxQuestions = signal<number>(3);
  public aiMessage = signal<string>('');
  public userTranscript = signal<string>('');
  public interviewReport = signal<InterviewMessage | null>(null);
  
  private subscriptions: Subscription[] = [];
  
  constructor(private core: Core) {}

  ngAfterViewInit() {
    // Programmatically mute the local video element to prevent hearing own voice.
    // The HTML muted attribute is unreliable with Angular's dynamic [srcObject] binding.
    if (this.localVideo?.nativeElement) {
      const video = this.localVideo.nativeElement;
      video.muted = true;
      video.volume = 0;
    }
  }

  async ngOnInit() {
    try {
      this.localStream = await navigator.mediaDevices.getUserMedia({ 
        video: true, 
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
          sampleRate: 16000
        }
      });

      const audioTrack = this.localStream.getAudioTracks()[0];
      if (audioTrack) {
        await audioTrack.applyConstraints({
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1
        });
      }
    } catch (err) {
      this.updateStatus('Failed to access camera/microphone', 'danger', err);
    }

    // Subscribe to interview messages
    this.subscriptions.push(
      this.core.messages$.subscribe((message: InterviewMessage) => {
        this.handleMessage(message);
      })
    );

    // Subscribe to AI speaking state
    this.subscriptions.push(
      this.core.isAiSpeaking$.subscribe((speaking: boolean) => {
        this.isAiSpeaking.set(speaking);
      })
    );
  }

  ngOnDestroy() {
    this.subscriptions.forEach(s => s.unsubscribe());
    this.endInterview();
  }

  private handleMessage(message: InterviewMessage): void {
    switch (message.type) {
      case 'audio':
        this.aiMessage.set(message.text || '');
        this.currentQuestion.update(q => Math.min(q + 1, this.maxQuestions()));
        break;
      case 'transcript':
        if (message.speaker === 'user') {
          this.userTranscript.set(message.text || '');
        }
        break;
      case 'evaluation':
        // score available as message.score if needed for future UI
        break;
      case 'report':
        this.interviewReport.set(message);
        break;
      case 'complete':
        this.updateStatus('Interview Complete!', 'success');
        this.aiMessage.set(message.message || 'Interview completed!');
        break;
    }
  }

  async startInterview() {
    this.interviewActive.set(true);
    this.updateStatus('Connecting to AI Interviewer...', 'warn');

    // Re-acquire media if stream was stopped (e.g. after a previous endInterview)
    if (!this.localStream || this.localStream.getTracks().every(t => t.readyState === 'ended')) {
      try {
        this.localStream = await navigator.mediaDevices.getUserMedia({
          video: true,
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            channelCount: 1,
            sampleRate: 16000
          }
        });
      } catch (err) {
        this.updateStatus('Failed to access camera/microphone', 'danger', err);
        this.interviewActive.set(false);
        return;
      }
    }

    try {
      // Pre-warm AudioContext while still inside the user-gesture callback so
      // the browser allows audio playback without a suspended-context delay.
      await this.core.prewarmAudio();

      await this.core.createPeerConnection(this.localStream);

      // Re-mute the video element after stream reassignment
      if (this.localVideo?.nativeElement) {
        this.localVideo.nativeElement.muted = true;
        this.localVideo.nativeElement.volume = 0;
      }

      // Wait for WebSocket to be ready before starting
      await this.core.waitForWebSocket();

      // Now start the interview
      this.core.startInterview();
      
      this.updateStatus('Interview in progress', 'success');
      this.currentQuestion.set(0);
    } catch (err) {
      this.updateStatus('Failed to connect', 'danger', err);
      this.interviewActive.set(false);
    }
  }

  async endInterview() {
    this.interviewActive.set(false);
    this.aiVideoActive.set(false);
    this.updateStatus('Session Ended', 'info');
    this.currentQuestion.set(0);
    this.aiMessage.set('');
    this.userTranscript.set('');
    this.interviewReport.set(null);

    await this.core.endInterview();
    this.localStream?.getTracks().forEach(t => t.stop());
    this.localStream = null;
  }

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
}