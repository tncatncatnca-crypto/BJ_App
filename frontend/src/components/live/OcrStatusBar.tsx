import React from 'react';
import { AlertTriangle, Eye, EyeOff, Pause, Play, ScanEye, X } from 'lucide-react';
import { Badge, Button } from '../ui/primitives';
import type { OcrAlertEvent, ShoeSnapshot } from '../../types/blackjack';

interface OcrStatusBarProps {
  snapshot: ShoeSnapshot;
  streamActive: boolean;
  alert: OcrAlertEvent | null;
  droppedMsg: string | null;
  pipOpen?: boolean;
  onTogglePip?: () => void;
  onPause: () => void;
  onResume: () => void;
  onMarkMyBox: () => void;
  onDismissDropped: () => void;
  onDismissAlert?: () => void;
}

export const OcrStatusBar: React.FC<OcrStatusBarProps> = ({
  snapshot,
  streamActive,
  alert,
  droppedMsg,
  pipOpen = false,
  onTogglePip,
  onPause,
  onResume,
  onMarkMyBox,
  onDismissDropped,
  onDismissAlert,
}) => {
  const { state, last_latency_ms, confidence, nickname_warning } = snapshot.ocr_status;
  const paused = state === 'PAUSED';
  const tone = state === 'RUNNING' ? 'positive' : paused ? 'warn' : 'neutral';

  if (!streamActive && !droppedMsg && state !== 'RUNNING' && state !== 'PAUSED') {
    return null;
  }

  return (
    <div className="space-y-2" data-testid="ocr-status-bar">
      <div className="flex flex-wrap items-center gap-2 rounded-md border border-stealth-border bg-stealth-panel px-3 py-2">
        <ScanEye className="h-4 w-4 text-stealth-muted" />
        <Badge tone={tone} data-testid="ocr-state-badge">
          OCR {state}
        </Badge>
        <Badge tone="neutral" data-testid="ocr-latency-badge">
          {last_latency_ms.toFixed(0)} ms/frame
        </Badge>
        <Badge tone="neutral">conf {(confidence * 100).toFixed(0)}%</Badge>
        <div className="ml-auto flex items-center gap-2">
          {streamActive && onTogglePip && (
            <Button
              size="sm"
              variant={pipOpen ? 'amber' : 'outline'}
              onClick={onTogglePip}
              data-testid="toggle-pip-btn"
            >
              {pipOpen ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              {pipOpen ? 'Hide PiP' : 'PiP Preview'}
            </Button>
          )}
          {paused ? (
            <Button size="sm" variant="amber" onClick={onResume} data-testid="ocr-resume-btn">
              <Play className="h-3.5 w-3.5" /> Resume OCR
            </Button>
          ) : (
            <Button
              size="sm"
              variant="outline"
              onClick={onPause}
              disabled={state !== 'RUNNING'}
              data-testid="ocr-pause-btn"
            >
              <Pause className="h-3.5 w-3.5" /> Pause OCR
            </Button>
          )}
        </div>
      </div>

      {(paused || alert) && (
        <div
          role="alert"
          data-testid="ocr-uncertain-banner"
          className="flex items-center gap-2 rounded-md border border-amber-600/60 bg-amber-950/60 px-3 py-2 text-xs font-mono text-amber-200"
        >
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>
            {alert?.message ??
              'OCR paused — enter any uncertain card manually, then click Resume OCR.'}
          </span>
          {!paused && onDismissAlert && (
            <button className="ml-auto" onClick={onDismissAlert} aria-label="Dismiss alert">
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      )}

      {nickname_warning && (
        <div
          role="status"
          data-testid="nickname-missing-banner"
          className="flex flex-wrap items-center gap-2 rounded-md border border-sky-700/60 bg-sky-950/50 px-3 py-2 text-xs font-mono text-sky-200"
        >
          Nickname not detected — counting table cards only
          <Button size="xs" variant="outline" className="ml-auto" onClick={onMarkMyBox} data-testid="mark-my-box-btn">
            Mark My Box
          </Button>
        </div>
      )}

      {droppedMsg && (
        <div
          role="alert"
          data-testid="stream-dropped-toast"
          className="flex items-center gap-2 rounded-md border border-rose-700/60 bg-rose-950/70 px-3 py-2 text-xs font-mono text-rose-200"
        >
          {droppedMsg}
          <button className="ml-auto" onClick={onDismissDropped} aria-label="Dismiss">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
    </div>
  );
};
