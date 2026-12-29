import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Camera, Crosshair, Save, Sparkles, StopCircle, X } from 'lucide-react';
import { Badge, Button, Select } from '../ui/primitives';
import { api } from '../../services/api';
import type { AutoDetectResponse, RoiBox, RoiCalibration, VisionDebugOverlay } from '../../types/blackjack';
import { VALID_RANKS } from '../../constants/countingSystems';

export type BoxKey = string; // 'dealer' | 'seat_N:cards' | 'seat_N:nick'

export interface FrameAckInfo {
  process_ms: number;
  nickname_seat_map: Record<string, string>;
  auto_calibration?: AutoDetectResponse;
  uncertain_seats?: string[];
  debug?: VisionDebugOverlay;
}

interface CalibrationOverlayProps {
  calibrations: RoiCalibration[];
  initialId: string;
  stream: MediaStream | null;
  lastAck: FrameAckInfo | null;
  nickname: string;
  onNicknameDetected?: (detectedNickname: string) => void;
  onStartCapture: (calibrationId: string) => void;
  onStopCapture: () => void;
  onCalibrationChanged: (calibrationId: string) => void;
  grabFrame: () => Promise<Blob | null>;
  onSaved: (cal: RoiCalibration) => void;
  onClose: () => void;
}

const MIN_SIZE = 0.01;

export function clampBox(b: RoiBox): RoiBox {
  const w = Math.min(1, Math.max(MIN_SIZE, b.w));
  const h = Math.min(1, Math.max(MIN_SIZE, b.h));
  const x = Math.min(1 - w, Math.max(0, b.x));
  const y = Math.min(1 - h, Math.max(0, b.y));
  return { x, y, w, h };
}

export function getBox(cal: RoiCalibration, key: BoxKey): RoiBox | null {
  if (key === 'dealer') return cal.dealer_roi;
  const [seatId, kind] = key.split(':');
  const seat = cal.seats_roi.find((s) => s.seat_id === seatId);
  if (!seat) return null;
  return kind === 'nick' ? seat.nickname_roi : seat.cards_roi;
}

export function setBox(cal: RoiCalibration, key: BoxKey, box: RoiBox): RoiCalibration {
  const next = clampBox(box);
  if (key === 'dealer') return { ...cal, dealer_roi: next };
  const [seatId, kind] = key.split(':');
  return {
    ...cal,
    seats_roi: cal.seats_roi.map((s) =>
      s.seat_id !== seatId
        ? s
        : kind === 'nick'
          ? { ...s, nickname_roi: next }
          : { ...s, cards_roi: next }
    ),
  };
}

export const CalibrationOverlay: React.FC<CalibrationOverlayProps> = ({
  calibrations,
  initialId,
  stream,
  lastAck,
  nickname,
  onNicknameDetected,
  onStartCapture,
  onStopCapture,
  onCalibrationChanged,
  grabFrame,
  onSaved,
  onClose,
}) => {
  const [calId, setCalId] = useState(initialId);
  const [draft, setDraft] = useState<RoiCalibration | null>(
    () => calibrations.find((c) => c.id === initialId) ?? calibrations[0] ?? null
  );
  const [selected, setSelected] = useState<BoxKey>('dealer');
  const [rank, setRank] = useState<string>('A');
  const [msg, setMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [detecting, setDetecting] = useState(false);
  const [detectedNickMap, setDetectedNickMap] = useState<Record<string, string>>({});
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    key: BoxKey;
    mode: 'move' | 'resize';
    startX: number;
    startY: number;
    orig: RoiBox;
  } | null>(null);

  useEffect(() => {
    const v = videoRef.current;
    if (!v) return;
    v.srcObject = stream;
    if (stream) void v.play().catch(() => undefined);
  }, [stream]);

  const applyAutoDetect = useCallback(
    (det: AutoDetectResponse) => {
      setDraft((cur) =>
        cur
          ? {
              ...cur,
              viewport: det.viewport,
              dealer_roi: det.dealer_roi,
              dealer_digital_roi: det.dealer_digital_roi,
              seats_roi: det.seats_roi,
              auto_detected: true,
              locked: false,
              detection_confidence: det.detection_confidence,
            }
          : cur
      );
      if (det.nickname_seat_map && Object.keys(det.nickname_seat_map).length > 0) {
        setDetectedNickMap(det.nickname_seat_map);
      }
      if (!nickname && det.detected_nickname) {
        onNicknameDetected?.(det.detected_nickname);
      }
      setMsg(
        `Auto-detected table (${Math.round(det.detection_confidence * 100)}%) — ${det.occupied_seats.length} active seat(s).`
      );
    },
    [nickname, onNicknameDetected]
  );

  useEffect(() => {
    if (lastAck?.auto_calibration && !draft?.locked) {
      applyAutoDetect(lastAck.auto_calibration);
    }
  }, [lastAck?.auto_calibration, draft?.locked, applyAutoDetect]);

  const handleSelectPreset = (id: string) => {
    const cal = calibrations.find((c) => c.id === id);
    if (!cal) return;
    setCalId(id);
    setDraft(cal);
    setSelected('dealer');
    onCalibrationChanged(id);
  };

  const keys = useMemo<BoxKey[]>(() => {
    if (!draft) return [];
    const out: BoxKey[] = ['dealer'];
    for (const s of draft.seats_roi) {
      out.push(`${s.seat_id}:cards`, `${s.seat_id}:nick`);
    }
    return out;
  }, [draft]);

  const onPointerDown = (e: React.PointerEvent, key: BoxKey, mode: 'move' | 'resize') => {
    if (!draft) return;
    const box = getBox(draft, key);
    if (!box) return;
    e.stopPropagation();
    (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
    setSelected(key);
    dragRef.current = { key, mode, startX: e.clientX, startY: e.clientY, orig: box };
  };

  const onPointerMove = useCallback((e: React.PointerEvent) => {
    const d = dragRef.current;
    const stage = stageRef.current;
    if (!d || !stage) return;
    const rect = stage.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;
    const dx = (e.clientX - d.startX) / rect.width;
    const dy = (e.clientY - d.startY) / rect.height;
    const next: RoiBox =
      d.mode === 'move'
        ? { ...d.orig, x: d.orig.x + dx, y: d.orig.y + dy }
        : { ...d.orig, w: d.orig.w + dx, h: d.orig.h + dy };
    setDraft((cur) => (cur ? { ...setBox(cur, d.key, next), locked: true, auto_detected: false } : cur));
  }, []);

  const endDrag = () => {
    dragRef.current = null;
  };

  const handleAutoDetect = async () => {
    if (!draft) return;
    const blob = await grabFrame();
    if (!blob) {
      setMsg('No live frame available — share the table tab first.');
      return;
    }
    setDetecting(true);
    try {
      const det = await api.autoDetectTable(blob, draft.studio, nickname);
      applyAutoDetect(det);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Auto-detect failed.');
    } finally {
      setDetecting(false);
    }
  };

  const handleGrab = async () => {
    if (!draft) return;
    const key = selected.endsWith(':nick') ? selected.replace(':nick', ':cards') : selected;
    const roi = getBox(draft, key);
    if (!roi) return;
    const blob = await grabFrame();
    if (!blob) {
      setMsg('No live frame available — share the table tab first.');
      return;
    }
    try {
      await api.captureCardTemplate(blob, draft.studio, rank, roi);
      setMsg(`Template for ${rank} saved (${draft.studio}).`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Template capture failed.');
    }
  };

  const handleSave = async () => {
    if (!draft) return;
    setSaving(true);
    try {
      const payload = draft.is_default
        ? { ...draft, name: `${draft.name} (custom)`, is_default: false }
        : draft;
      const saved = await api.saveCalibration(payload, draft.is_default ? undefined : draft.id);
      onSaved(saved);
      onClose();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Could not save calibration.');
    } finally {
      setSaving(false);
    }
  };

  const activeNickMap = useMemo(
    () => ({ ...detectedNickMap, ...(lastAck?.nickname_seat_map ?? {}) }),
    [detectedNickMap, lastAck?.nickname_seat_map]
  );

  const matchedSeat = Object.entries(activeNickMap).find(
    ([, name]) => nickname && name.toLowerCase().includes(nickname.toLowerCase())
  )?.[0];

  return (
    <div
      className="fixed inset-0 z-50 flex flex-col bg-stealth-bg"
      data-testid="calibration-overlay"
      role="dialog"
      aria-modal="true"
    >
      <div className="flex flex-wrap items-center gap-2 border-b border-stealth-border bg-stealth-panel px-4 py-2">
        <h2 className="text-sm font-semibold text-stealth-text">Calibrate Screen ROIs</h2>
        <Select
          value={calId}
          onChange={(e) => handleSelectPreset(e.target.value)}
          data-testid="calibration-preset-select"
          className="w-56"
        >
          {calibrations.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
        {stream ? (
          <Button size="sm" variant="danger" onClick={onStopCapture} data-testid="calibration-stop-share">
            <StopCircle className="h-3.5 w-3.5" /> Stop Sharing
          </Button>
        ) : (
          <Button size="sm" variant="primary" onClick={() => onStartCapture(calId)} data-testid="calibration-share">
            <Camera className="h-3.5 w-3.5" /> Share Table Tab
          </Button>
        )}
        <Button
          size="sm"
          variant="outline"
          disabled={!stream || detecting}
          onClick={() => void handleAutoDetect()}
          data-testid="auto-detect-btn"
        >
          <Sparkles className="h-3.5 w-3.5" /> Auto-Detect Table &amp; Seats
        </Button>
        <Badge tone="neutral" data-testid="calibration-latency">
          {lastAck ? `${lastAck.process_ms.toFixed(0)} ms/frame` : '— ms/frame'}
        </Badge>
        <Badge tone={matchedSeat ? 'positive' : 'warn'} data-testid="calibration-nickname-readout">
          {nickname
            ? matchedSeat
              ? `"${nickname}" → ${matchedSeat}`
              : `"${nickname}" not detected`
            : 'No nickname set'}
        </Badge>
        <div className="ml-auto flex items-center gap-2">
          <Button size="sm" variant="primary" disabled={saving || !draft} onClick={() => void handleSave()} data-testid="calibration-save">
            <Save className="h-3.5 w-3.5" /> Save &amp; OK
          </Button>
          <Button size="sm" variant="ghost" onClick={onClose} data-testid="calibration-cancel">
            <X className="h-3.5 w-3.5" /> Cancel
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-b border-stealth-border px-4 py-2 text-xs font-mono">
        <span className="text-stealth-muted">Box:</span>
        <Select value={selected} onChange={(e) => setSelected(e.target.value)} className="w-40" data-testid="calibration-box-select">
          {keys.map((k) => (
            <option key={k} value={k}>
              {k}
            </option>
          ))}
        </Select>
        <span className="text-stealth-muted ml-3">Rank:</span>
        <Select value={rank} onChange={(e) => setRank(e.target.value)} className="w-20" data-testid="calibration-rank-select">
          {VALID_RANKS.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </Select>
        <Button size="sm" variant="outline" onClick={() => void handleGrab()} disabled={!stream} data-testid="grab-template-btn">
          <Crosshair className="h-3.5 w-3.5" /> Grab Card Template from ROI
        </Button>
        {msg && <span className="text-amber-300" data-testid="calibration-msg">{msg}</span>}
      </div>

      <div className="flex flex-1 items-center justify-center overflow-hidden p-4">
        <div
          ref={stageRef}
          className="relative max-h-full max-w-full select-none bg-black"
          style={{ aspectRatio: `${draft?.ref_width ?? 1920} / ${draft?.ref_height ?? 1080}`, height: '100%' }}
          onPointerMove={onPointerMove}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
          data-testid="calibration-stage"
        >
          <video ref={videoRef} muted playsInline className="absolute inset-0 h-full w-full object-fill" />
          {!stream && (
            <div className="absolute inset-0 flex items-center justify-center text-xs font-mono text-stealth-muted">
              Share the table tab to preview the live stream and position the boxes.
            </div>
          )}
          {draft &&
            keys.map((key) => {
              const b = getBox(draft, key);
              if (!b) return null;
              const isSel = key === selected;
              const isNick = key.endsWith(':nick');
              const color = key === 'dealer' ? 'border-sky-400' : isNick ? 'border-violet-400' : 'border-emerald-400';
              return (
                <div
                  key={key}
                  data-testid={`roi-${key}`}
                  onPointerDown={(e) => onPointerDown(e, key, 'move')}
                  className={`absolute cursor-move border-2 ${color} ${isSel ? 'bg-white/10' : ''}`}
                  style={{
                    left: `${b.x * 100}%`,
                    top: `${b.y * 100}%`,
                    width: `${b.w * 100}%`,
                    height: `${b.h * 100}%`,
                  }}
                >
                  <span className="absolute -top-4 left-0 bg-black/70 px-1 text-[10px] font-mono text-white">
                    {key.replace(':cards', '').replace(':nick', ' name')}
                  </span>
                  <div
                    data-testid={`roi-handle-${key}`}
                    onPointerDown={(e) => onPointerDown(e, key, 'resize')}
                    className="absolute -bottom-1 -right-1 h-3 w-3 cursor-nwse-resize rounded-sm bg-white"
                  />
                </div>
              );
            })}
        </div>
      </div>
    </div>
  );
};
