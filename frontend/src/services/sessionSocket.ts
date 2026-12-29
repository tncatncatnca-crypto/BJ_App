import type { OcrAlertEvent, ShoeSnapshot } from '../types/blackjack';
import { API_BASE_URL, getStoredLanToken } from './api';

export interface SessionSocketCallbacks {
  onState: (snap: ShoeSnapshot) => void;
  onOcrAlert: (alert: OcrAlertEvent) => void;
  onStatusChange: (connected: boolean) => void;
  onUnauthorized: () => void;
}

export class SessionSocketClient {
  private ws: WebSocket | null = null;
  private reconnectDelayMs = 500;
  private reconnectTimer: number | null = null;
  private pingTimer: number | null = null;
  private stopped = false;
  private role: 'desktop' | 'companion';
  private cb: SessionSocketCallbacks;

  constructor(role: 'desktop' | 'companion', cb: SessionSocketCallbacks) {
    this.role = role;
    this.cb = cb;
  }

  connect(): void {
    this.stopped = false;
    this._open();
  }

  disconnect(): void {
    this.stopped = true;
    if (this.reconnectTimer !== null) window.clearTimeout(this.reconnectTimer);
    if (this.pingTimer !== null) window.clearInterval(this.pingTimer);
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }

  send(payload: Record<string, unknown>): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    }
  }

  private _open(): void {
    if (this.stopped) return;
    const token = getStoredLanToken();
    const qs = new URLSearchParams({ role: this.role });
    if (token) qs.set('token', token);
    const wsBase = API_BASE_URL
      ? API_BASE_URL.replace(/^http/i, 'ws')
      : `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}`;
    const url = `${wsBase}/ws/session?${qs.toString()}`;

    const ws = new WebSocket(url);
    this.ws = ws;

    ws.onopen = () => {
      this.reconnectDelayMs = 500;
      this.cb.onStatusChange(true);
      if (this.pingTimer !== null) window.clearInterval(this.pingTimer);
      this.pingTimer = window.setInterval(() => {
        this.send({ type: 'ping' });
      }, 20000);
    };

    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg?.type === 'shoe_state') {
          this.cb.onState(msg as ShoeSnapshot);
        } else if (msg?.type === 'ocr_alert') {
          this.cb.onOcrAlert(msg as OcrAlertEvent);
        }
      } catch {
        // ignore malformed frames
      }
    };

    ws.onclose = (evt) => {
      this.cb.onStatusChange(false);
      if (this.pingTimer !== null) {
        window.clearInterval(this.pingTimer);
        this.pingTimer = null;
      }
      if (evt.code === 4401) {
        this.cb.onUnauthorized();
        return;
      }
      if (!this.stopped) {
        this.reconnectTimer = window.setTimeout(() => {
          this.reconnectDelayMs = Math.min(3000, this.reconnectDelayMs * 1.5);
          this._open();
        }, this.reconnectDelayMs);
      }
    };

    ws.onerror = () => {
      ws.close();
    };
  }
}
