/**
 * Desktop screen capture (getDisplayMedia) -> RAM-only OffscreenCanvas sampling
 * with pixel-diff motion gating and 1-in-flight /ws/vision binary streaming.
 */

import type { AutoDetectResponse, VisionDebugOverlay } from '../types/blackjack';

export interface VisionCaptureCallbacks {
  onStreamStarted: (stream: MediaStream) => void;
  onStreamEnded: (reason: string) => void;
  onFrameAck: (ack: {
    seq: number;
    process_ms: number;
    paused: boolean;
    nickname_seat_map?: Record<string, string>;
    auto_calibration?: AutoDetectResponse;
    uncertain_seats?: string[];
    debug?: VisionDebugOverlay;
  }) => void;
  onError: (msg: string) => void;
}

export class VisionCaptureService {
  private stream: MediaStream | null = null;
  private video: HTMLVideoElement | null = null;
  private canvas: HTMLCanvasElement | null = null;
  private diffCanvas: HTMLCanvasElement | null = null;
  private prevDiffData: Uint8ClampedArray | null = null;
  private worker: Worker | null = null;
  private ws: WebSocket | null = null;
  private inFlight = false;
  private inFlightSince = 0;
  private lastVideoW = 0;
  private lastVideoH = 0;
  private forceNextFrames = 3;
  private settleFramesRemaining = 0;
  private lastSentAt = 0;
  private debugEnabled = false;
  private cb: VisionCaptureCallbacks;

  constructor(cb: VisionCaptureCallbacks) {
    this.cb = cb;
  }

  getMediaStream(): MediaStream | null {
    return this.stream;
  }

  isRunning(): boolean {
    return this.stream !== null;
  }

  async start(calibrationId: string): Promise<boolean> {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
      this.cb.onError('Screen capture (getDisplayMedia) is not supported in this browser—use Manual Mode.');
      return false;
    }

    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: {
          width: { ideal: 1920 },
          height: { ideal: 1080 },
          frameRate: { ideal: 10, max: 15 },
        },
        audio: false,
      });

      this.stream = stream;
      const track = stream.getVideoTracks()[0];
      if (track) {
        track.onended = () => {
          this.stop('Screen capture ended — switched to Manual Mode with count preserved.');
        };
      }

      const video = document.createElement('video');
      video.srcObject = stream;
      video.muted = true;
      video.playsInline = true;
      await video.play();
      this.video = video;

      this.canvas = document.createElement('canvas');
      this.diffCanvas = document.createElement('canvas');
      this.diffCanvas.width = 160;
      this.diffCanvas.height = 90;
      this.prevDiffData = null;
      this.forceNextFrames = 4;
      this.settleFramesRemaining = 0;
      this.lastSentAt = 0;

      this._openVisionSocket(calibrationId);
      this._startWorker();
      this.cb.onStreamStarted(stream);
      return true;
    } catch (err) {
      const name = err instanceof Error ? err.name : '';
      if (name === 'NotAllowedError') {
        this.cb.onError('Screen capture permission denied — continue in Manual Mode or retry.');
      } else {
        this.cb.onError(`Could not start screen capture: ${err instanceof Error ? err.message : String(err)}`);
      }
      return false;
    }
  }

  updateCalibration(calibrationId: string): void {
    this.forceNextFrames = 3;
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'set_calibration', calibration_id: calibrationId }));
    }
  }

  forceNicknameScan(): void {
    this.forceNextFrames = 2;
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'force_nickname_scan' }));
    }
  }

  requestAutoDetect(): void {
    this.forceNextFrames = 3;
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'auto_detect' }));
    }
  }

  /** Toggle metadata-only debug overlay telemetry on /ws/vision (used by the Live PiP Debug Preview). */
  setDebug(enabled: boolean): void {
    this.debugEnabled = enabled;
    if (enabled) this.forceNextFrames = Math.max(this.forceNextFrames, 2);
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'set_debug', enabled }));
    }
  }

  /** Capture a single in-memory JPEG Blob for the Calibration Overlay's 'Grab Card Template' helper. */
  async grabCurrentFrameBlob(): Promise<Blob | null> {
    if (!this.video || this.video.videoWidth === 0) return null;
    const c = document.createElement('canvas');
    c.width = this.video.videoWidth;
    c.height = this.video.videoHeight;
    const ctx = c.getContext('2d');
    if (!ctx) return null;
    ctx.drawImage(this.video, 0, 0, c.width, c.height);
    return new Promise((resolve) => c.toBlob((b) => resolve(b), 'image/jpeg', 0.92));
  }

  stop(reason = 'Screen capture stopped — Manual Mode active.'): void {
    if (this.worker) {
      this.worker.postMessage({ cmd: 'stop' });
      this.worker.terminate();
      this.worker = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    if (this.stream) {
      this.stream.getTracks().forEach((t) => {
        t.onended = null;
        t.stop();
      });
      this.stream = null;
    }
    if (this.video) {
      this.video.srcObject = null;
      this.video = null;
    }
    this.inFlight = false;
    this.prevDiffData = null;
    this.cb.onStreamEnded(reason);
  }

  private _openVisionSocket(calibrationId: string): void {
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
    const dbg = this.debugEnabled ? '&debug=1' : '';
    const url = `${proto}://${window.location.host}/ws/vision?calibration_id=${encodeURIComponent(calibrationId)}${dbg}`;
    const ws = new WebSocket(url);
    ws.binaryType = 'arraybuffer';
    this.ws = ws;
    this.inFlight = false;

    ws.onmessage = (evt) => {
      this.inFlight = false;
      try {
        const ack = JSON.parse(evt.data);
        if (ack?.type === 'frame_ack') {
          this.cb.onFrameAck(ack);
        }
      } catch {
        // ignore
      }
    };
    ws.onclose = () => {
      this.inFlight = false;
    };
  }

  private _startWorker(): void {
    const worker = new Worker(new URL('../workers/frameTicker.worker.ts', import.meta.url), {
      type: 'module',
    });
    worker.onmessage = () => {
      void this._sampleAndSend();
    };
    worker.postMessage({ cmd: 'start', intervalMs: 220 }); // ~4.5 FPS
    this.worker = worker;
  }

  private _hasVisualMotion(): boolean {
    if (!this.video || !this.diffCanvas || this.video.readyState < 2) return false;
    try {
      const ctx = this.diffCanvas.getContext('2d', { willReadFrequently: true });
      if (!ctx) return true;
      ctx.drawImage(this.video, 0, 0, 160, 90);
      const data = ctx.getImageData(0, 0, 160, 90).data;

      if (!this.prevDiffData || this.forceNextFrames > 0) {
        this.prevDiffData = new Uint8ClampedArray(data);
        if (this.forceNextFrames > 0) this.forceNextFrames -= 1;
        return true;
      }

      let changed = 0;
      // Sample every 4th pixel for < 0.3 ms motion check
      for (let i = 0; i < data.length; i += 16) {
        const diff =
          Math.abs(data[i] - this.prevDiffData[i]) +
          Math.abs(data[i + 1] - this.prevDiffData[i + 1]) +
          Math.abs(data[i + 2] - this.prevDiffData[i + 2]);
        if (diff > 32) changed += 1;
      }
      this.prevDiffData.set(data);
      if (changed > 6) {
        // Send 4 trailing settle frames after motion stops so backend 3-frame consensus & 4-frame round-clear complete
        this.settleFramesRemaining = 4;
        return true;
      }
      if (this.settleFramesRemaining > 0) {
        this.settleFramesRemaining -= 1;
        return true;
      }
      // Keepalive heartbeat for static/paused videos so cards & round clears never stall
      if (Date.now() - this.lastSentAt >= 1200) {
        return true;
      }
      return false;
    } catch {
      // Transient InvalidStateError during fullscreen surface transition
      return false;
    }
  }

  private async _sampleAndSend(): Promise<void> {
    if (this.inFlight) {
      // Watchdog: recover automatically if a fullscreen transition dropped an ack or toBlob callback
      if (Date.now() - this.inFlightSince > 3000) {
        this.inFlight = false;
      } else {
        return;
      }
    }
    if (!this.video || !this.canvas || !this.ws) return;
    if (this.ws.readyState !== WebSocket.OPEN) return;
    if (this.video.readyState < 2) return;
    const vw = this.video.videoWidth;
    const vh = this.video.videoHeight;
    if (!vw || !vh) return;

    // Detect fullscreen / window resize on the captured stream and force fresh frames cleanly
    if (vw !== this.lastVideoW || vh !== this.lastVideoH) {
      this.lastVideoW = vw;
      this.lastVideoH = vh;
      this.prevDiffData = null;
      this.forceNextFrames = 2;
    }

    if (!this._hasVisualMotion()) return;

    // Cap at 1280x720 preserving aspect ratio (prevents 4K fullscreen memory spikes & cuts encode/decode latency)
    const scale = Math.min(1, 1280 / vw, 720 / vh);
    const w = Math.max(2, Math.round(vw * scale));
    const h = Math.max(2, Math.round(vh * scale));
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
    const ctx = this.canvas.getContext('2d');
    if (!ctx) return;

    try {
      ctx.drawImage(this.video, 0, 0, w, h);
    } catch {
      return;
    }

    this.inFlight = true;
    this.inFlightSince = Date.now();
    this.lastSentAt = this.inFlightSince;
    try {
      this.canvas.toBlob(
        async (blob) => {
          if (!blob || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
            this.inFlight = false;
            return;
          }
          try {
            const buf = await blob.arrayBuffer();
            if (this.ws && this.ws.readyState === WebSocket.OPEN) {
              this.ws.send(buf);
            } else {
              this.inFlight = false;
            }
          } catch {
            this.inFlight = false;
          }
        },
        'image/jpeg',
        0.85
      );
    } catch {
      this.inFlight = false;
    }
  }
}
