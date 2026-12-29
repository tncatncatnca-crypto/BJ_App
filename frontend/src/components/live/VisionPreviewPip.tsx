import React, { useEffect, useRef, useState } from 'react';
import { GripHorizontal, Maximize2, Minimize2, Pencil, Save, X } from 'lucide-react';
import type { RoiBox, VisionDebugCard, VisionDebugOverlay } from '../../types/blackjack';

interface VisionPreviewPipProps {
  stream: MediaStream | null;
  debug: VisionDebugOverlay | null;
  latencyMs: number;
  onClose: () => void;
  onSaveRois?: (zones: Record<string, RoiBox>) => Promise<void> | void;
}

const SUIT_SYM: Record<string, string> = { S: '♠', H: '♥', D: '♦', C: '♣' };
const SIZE_PRESETS = [
  { key: 'S', label: 'Compact', width: 380 },
  { key: 'M', label: 'Large', width: 600 },
  { key: 'L', label: 'Expanded', width: 840 },
] as const;

function seatShortLabel(seatId: string): string {
  if (seatId === 'dealer') return 'Dealer';
  if (seatId.startsWith('seat_')) return `Seat ${seatId.slice(5)}`;
  return seatId;
}

function formatSingleCard(card: VisionDebugCard): string {
  if (!card.rank) return '?';
  const suit = card.suit ? SUIT_SYM[card.suit] ?? '' : '';
  return `${card.rank}${suit}`;
}

export const VisionPreviewPip: React.FC<VisionPreviewPipProps> = ({
  stream,
  debug,
  latencyMs,
  onClose,
  onSaveRois,
}) => {
  const [minimized, setMinimized] = useState(false);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [draftZones, setDraftZones] = useState<Record<string, RoiBox>>({});
  const [pipWidth, setPipWidth] = useState<number>(() =>
    typeof window !== 'undefined' ? Math.min(600, Math.max(360, window.innerWidth - 48)) : 600
  );
  const [pos, setPos] = useState<{ x: number; y: number }>({ x: 16, y: 16 });
  const dragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(null);
  const resizeRef = useRef<{ startX: number; origW: number } | null>(null);
  const roiDragRef = useRef<{
    id: string;
    mode: 'move' | 'resize';
    startX: number;
    startY: number;
    orig: RoiBox;
  } | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const debugRef = useRef<VisionDebugOverlay | null>(debug);
  debugRef.current = debug;
  const editingRef = useRef<boolean>(editing);
  editingRef.current = editing;

  // Bind local MediaStream into an off-DOM video element (strictly browser RAM)
  useEffect(() => {
    if (!stream) return;
    const vid = document.createElement('video');
    vid.srcObject = stream;
    vid.muted = true;
    vid.playsInline = true;
    void vid.play().catch(() => {});
    videoRef.current = vid;
    return () => {
      vid.srcObject = null;
      videoRef.current = null;
    };
  }, [stream]);

  // Real-time canvas render loop drawing local video + non-overlapping metadata overlays
  useEffect(() => {
    if (minimized || !stream) return;
    let rafId = 0;

    const draw = () => {
      const canvas = canvasRef.current;
      const vid = videoRef.current;
      if (canvas && vid && vid.readyState >= 2 && vid.videoWidth > 0 && vid.videoHeight > 0) {
        const cw = canvas.width;
        const ch = canvas.height;
        const ctx = canvas.getContext('2d');
        if (ctx) {
          try {
            ctx.drawImage(vid, 0, 0, cw, ch);
          } catch {
            rafId = window.requestAnimationFrame(draw);
            return;
          }
          const ov = debugRef.current;
          if (ov) {
            // 1. Detected table viewport (cyan dashed)
            const vp = ov.viewport;
            ctx.save();
            ctx.strokeStyle = '#22d3ee';
            ctx.lineWidth = 2.5;
            ctx.setLineDash([8, 5]);
            ctx.strokeRect(vp.x * cw, vp.y * ch, vp.w * cw, vp.h * ch);
            ctx.setLineDash([]);
            ctx.fillStyle = 'rgba(8, 145, 178, 0.9)';
            ctx.fillRect(vp.x * cw, Math.max(0, vp.y * ch - 20), 62, 20);
            ctx.fillStyle = '#ecfeff';
            ctx.font = 'bold 13px monospace';
            ctx.fillText('TABLE', vp.x * cw + 6, Math.max(14, vp.y * ch - 5));
            ctx.restore();

            if (!editingRef.current) {
              // 2. Dealer + Seats 1-7 zones (compact tag inside bottom-left so it never hits card pills above)
              const zoneById = new Map<string, RoiBox>();
              for (const z of ov.zones) {
                zoneById.set(z.id, z.box);
                const zx = z.box.x * cw;
                const zy = z.box.y * ch;
                const zw = z.box.w * cw;
                const zh = z.box.h * ch;
                const stroke =
                  z.state === 'uncertain'
                    ? '#f59e0b'
                    : z.state === 'committed'
                      ? '#34d399'
                      : 'rgba(148, 163, 184, 0.65)';
                ctx.save();
                ctx.strokeStyle = stroke;
                ctx.lineWidth = z.state === 'idle' ? 1.5 : 2.5;
                ctx.strokeRect(zx, zy, zw, zh);
                ctx.fillStyle = 'rgba(15, 23, 42, 0.80)';
                const tag = z.id === 'dealer' ? 'DEALER' : `S${z.id.slice(5)}`;
                ctx.font = 'bold 11px monospace';
                const tw = ctx.measureText(tag).width;
                ctx.fillRect(zx + 2, zy + zh - 16, tw + 6, 14);
                ctx.fillStyle = stroke;
                ctx.fillText(tag, zx + 5, zy + zh - 5);
                ctx.restore();
              }

              // 3. Individual card boxes (green / yellow glare / red occluded) + grouped per-seat label pills
              const cardsBySeat = new Map<string, VisionDebugCard[]>();
              for (const c of ov.cards) {
                const list = cardsBySeat.get(c.seat_id) ?? [];
                list.push(c);
                cardsBySeat.set(c.seat_id, list);

                const bx = c.box.x * cw;
                const by = c.box.y * ch;
                const bw = c.box.w * cw;
                const bh = c.box.h * ch;
                const border =
                  c.occluded || c.confidence < 0.60
                    ? '#ef4444'
                    : c.glare
                      ? '#facc15'
                      : '#22c55e';
                ctx.save();
                ctx.strokeStyle = border;
                ctx.lineWidth = 2.5;
                ctx.strokeRect(bx, by, bw, bh);
                ctx.restore();
              }

              // Draw one clean, collision-free label pill per seat with full suit symbols (e.g. "Seat 4: 4♥ 8♠ [91%]")
              const placedPills: Array<{ x0: number; y0: number; x1: number; y1: number }> = [];
              for (const [seatId, list] of cardsBySeat.entries()) {
                const zBox = zoneById.get(seatId);
                const anchorX = zBox ? zBox.x * cw : list[0].box.x * cw;
                let anchorY = (zBox ? zBox.y * ch : list[0].box.y * ch) - 6;

                const avgConf = list.reduce((acc, item) => acc + item.confidence, 0) / list.length;
                const anyBad = list.some((item) => item.occluded || item.confidence < 0.60);
                const anyGlare = list.some((item) => item.glare);
                const cardsStr = list.map(formatSingleCard).join(' ');
                const label = `${seatShortLabel(seatId)}: ${cardsStr} [${Math.round(avgConf * 100)}%]`;

                ctx.save();
                ctx.font = 'bold 13px monospace';
                const pillW = ctx.measureText(label).width + 12;
                const pillH = 20;
                const lx = Math.max(4, Math.min(cw - pillW - 4, anchorX));
                let ly = Math.max(pillH + 2, anchorY);

                // Stack upward if this pill overlaps any already-placed seat pill
                for (let tries = 0; tries < 6; tries++) {
                  const hit = placedPills.some(
                    (p) => lx < p.x1 + 4 && lx + pillW > p.x0 - 4 && ly - pillH < p.y1 + 2 && ly > p.y0 - 2
                  );
                  if (!hit) break;
                  ly = Math.max(pillH + 2, ly - (pillH + 3));
                }
                placedPills.push({ x0: lx, y0: ly - pillH, x1: lx + pillW, y1: ly });

                ctx.fillStyle = 'rgba(10, 14, 20, 0.92)';
                ctx.fillRect(lx, ly - pillH, pillW, pillH);
                ctx.strokeStyle = anyBad ? '#ef4444' : anyGlare ? '#facc15' : '#22c55e';
                ctx.lineWidth = 1.5;
                ctx.strokeRect(lx, ly - pillH, pillW, pillH);
                ctx.fillStyle = anyBad ? '#fca5a5' : anyGlare ? '#fde047' : '#f1f5f9';
                ctx.fillText(label, lx + 6, ly - 5);
                ctx.restore();
              }
            }
          }
        }
      }
      rafId = window.requestAnimationFrame(draw);
    };

    rafId = window.requestAnimationFrame(draw);
    return () => window.cancelAnimationFrame(rafId);
  }, [minimized, stream]);

  // Window drag, corner resize, and inline ROI drag/resize handlers
  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      const d = dragRef.current;
      if (d) {
        const dx = e.clientX - d.startX;
        const dy = e.clientY - d.startY;
        setPos({
          x: Math.max(8, d.origX - dx),
          y: Math.max(8, d.origY - dy),
        });
      }
      const r = resizeRef.current;
      if (r) {
        const delta = r.startX - e.clientX;
        const maxW = Math.min(1100, window.innerWidth - 32);
        setPipWidth(Math.max(320, Math.min(maxW, Math.round(r.origW + delta))));
      }
      const rd = roiDragRef.current;
      if (rd && stageRef.current) {
        const rect = stageRef.current.getBoundingClientRect();
        const dx = (e.clientX - rd.startX) / Math.max(1, rect.width);
        const dy = (e.clientY - rd.startY) / Math.max(1, rect.height);
        setDraftZones((prev) => {
          const cur = prev[rd.id] ?? rd.orig;
          let next: RoiBox;
          if (rd.mode === 'move') {
            const nx = Math.max(0, Math.min(1 - cur.w, rd.orig.x + dx));
            const ny = Math.max(0, Math.min(1 - cur.h, rd.orig.y + dy));
            next = { ...cur, x: Number(nx.toFixed(4)), y: Number(ny.toFixed(4)) };
          } else {
            const nw = Math.max(0.04, Math.min(1 - rd.orig.x, rd.orig.w + dx));
            const nh = Math.max(0.04, Math.min(1 - rd.orig.y, rd.orig.h + dy));
            next = { ...cur, w: Number(nw.toFixed(4)), h: Number(nh.toFixed(4)) };
          }
          return { ...prev, [rd.id]: next };
        });
      }
    };
    const onUp = () => {
      dragRef.current = null;
      resizeRef.current = null;
      roiDragRef.current = null;
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, []);

  if (!stream) return null;

  const enterEditMode = () => {
    const initial: Record<string, RoiBox> = {};
    for (const z of debug?.zones ?? []) {
      initial[z.id] = { ...z.box };
    }
    setDraftZones(initial);
    setEditing(true);
  };

  const handleSave = async () => {
    if (!onSaveRois || Object.keys(draftZones).length === 0) {
      setEditing(false);
      return;
    }
    setSaving(true);
    try {
      await onSaveRois(draftZones);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  const startDrag = (e: React.MouseEvent) => {
    dragRef.current = { startX: e.clientX, startY: e.clientY, origX: pos.x, origY: pos.y };
  };

  const startResize = (e: React.MouseEvent) => {
    e.stopPropagation();
    resizeRef.current = { startX: e.clientX, origW: pipWidth };
  };

  const pipHeight = Math.round((pipWidth * 9) / 16);

  return (
    <div
      data-testid="vision-pip-preview"
      style={{ right: `${pos.x}px`, bottom: `${pos.y}px` }}
      className="fixed z-40 rounded-lg border border-stealth-border bg-stealth-panel/95 shadow-2xl backdrop-blur-sm select-none"
    >
      {/* Top-left corner resize handle */}
      {!minimized && (
        <div
          onMouseDown={startResize}
          title="Drag to resize Vision PiP"
          data-testid="vision-pip-resize-handle"
          className="absolute -left-1.5 -top-1.5 h-4 w-4 cursor-nwse-resize rounded-tl-md border-l-2 border-t-2 border-cyan-400/80 hover:border-cyan-300"
        />
      )}

      <div
        onMouseDown={startDrag}
        className="flex items-center gap-2 border-b border-stealth-border px-2.5 py-1.5 cursor-move text-[11px] font-mono text-stealth-text"
      >
        <GripHorizontal className="h-3.5 w-3.5 text-stealth-muted" />
        <span className="font-semibold">Vision PiP</span>
        <span className="text-[10px] text-stealth-muted">{latencyMs.toFixed(0)}ms</span>

        {!minimized && (
          <div className="ml-1 flex items-center gap-0.5 rounded border border-stealth-border bg-stealth-bg p-0.5">
            {SIZE_PRESETS.map((p) => {
              const active = Math.abs(pipWidth - p.width) < 40;
              return (
                <button
                  key={p.key}
                  type="button"
                  title={`${p.label} (${p.width}px)`}
                  onMouseDown={(e) => e.stopPropagation()}
                  onClick={(e) => {
                    e.stopPropagation();
                    const maxW = Math.min(1100, window.innerWidth - 32);
                    setPipWidth(Math.min(maxW, p.width));
                  }}
                  className={`rounded px-1.5 py-0.5 text-[10px] font-bold transition-colors ${
                    active
                      ? 'bg-cyan-500/25 text-cyan-300'
                      : 'text-stealth-muted hover:text-stealth-text'
                  }`}
                >
                  {p.key}
                </button>
              );
            })}
          </div>
        )}

        {!minimized && onSaveRois && (
          <div className="ml-1 flex items-center gap-1">
            {editing ? (
              <>
                <button
                  type="button"
                  disabled={saving}
                  onMouseDown={(e) => e.stopPropagation()}
                  onClick={(e) => {
                    e.stopPropagation();
                    void handleSave();
                  }}
                  data-testid="pip-save-rois-btn"
                  className="inline-flex items-center gap-1 rounded bg-emerald-600/80 px-2 py-0.5 text-[10px] font-bold text-white hover:bg-emerald-500"
                >
                  <Save className="h-3 w-3" /> {saving ? 'Saving…' : 'Save ROIs'}
                </button>
                <button
                  type="button"
                  onMouseDown={(e) => e.stopPropagation()}
                  onClick={(e) => {
                    e.stopPropagation();
                    setEditing(false);
                  }}
                  className="rounded border border-stealth-border px-1.5 py-0.5 text-[10px] text-stealth-muted hover:text-stealth-text"
                >
                  Cancel
                </button>
              </>
            ) : (
              <button
                type="button"
                disabled={!debug || debug.zones.length === 0}
                onMouseDown={(e) => e.stopPropagation()}
                onClick={(e) => {
                  e.stopPropagation();
                  enterEditMode();
                }}
                data-testid="pip-edit-rois-btn"
                className="inline-flex items-center gap-1 rounded border border-stealth-border px-2 py-0.5 text-[10px] text-amber-300 hover:bg-stealth-elevated disabled:opacity-40"
              >
                <Pencil className="h-3 w-3" /> Edit ROIs
              </button>
            )}
          </div>
        )}

        <div className="ml-auto flex items-center gap-1">
          <button
            type="button"
            onMouseDown={(e) => e.stopPropagation()}
            onClick={(e) => {
              e.stopPropagation();
              setMinimized((m) => !m);
            }}
            aria-label={minimized ? 'Expand Vision Preview' : 'Minimize Vision Preview'}
            className="rounded p-0.5 text-stealth-muted hover:bg-stealth-elevated hover:text-stealth-text"
          >
            {minimized ? <Maximize2 className="h-3.5 w-3.5" /> : <Minimize2 className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onMouseDown={(e) => e.stopPropagation()}
            onClick={(e) => {
              e.stopPropagation();
              onClose();
            }}
            aria-label="Close Vision Preview"
            className="rounded p-0.5 text-stealth-muted hover:bg-stealth-elevated hover:text-stealth-text"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {!minimized && (
        <div className="p-2 space-y-1.5">
          <div
            ref={stageRef}
            style={{ width: `${pipWidth}px`, height: `${pipHeight}px` }}
            className="relative overflow-hidden rounded border border-stealth-border bg-black"
          >
            <canvas
              ref={canvasRef}
              width={960}
              height={540}
              style={{ width: `${pipWidth}px`, height: `${pipHeight}px` }}
              data-testid="vision-pip-canvas"
              className="block"
            />

            {/* Inline interactive ROI drag/resize boxes when Edit ROIs is active */}
            {editing &&
              Object.entries(draftZones).map(([id, box]) => {
                const isDealer = id === 'dealer';
                return (
                  <div
                    key={id}
                    onMouseDown={(e) => {
                      e.stopPropagation();
                      roiDragRef.current = {
                        id,
                        mode: 'move',
                        startX: e.clientX,
                        startY: e.clientY,
                        orig: { ...box },
                      };
                    }}
                    style={{
                      left: `${box.x * 100}%`,
                      top: `${box.y * 100}%`,
                      width: `${box.w * 100}%`,
                      height: `${box.h * 100}%`,
                    }}
                    className={`absolute cursor-move border-2 ${
                      isDealer
                        ? 'border-amber-400 bg-amber-400/15'
                        : 'border-emerald-400 bg-emerald-400/15'
                    }`}
                  >
                    <span
                      className={`absolute left-0 top-0 px-1 text-[10px] font-mono font-bold ${
                        isDealer ? 'bg-amber-500 text-black' : 'bg-emerald-500 text-black'
                      }`}
                    >
                      {isDealer ? 'DEALER' : `S${id.slice(5)}`}
                    </span>
                    <div
                      onMouseDown={(e) => {
                        e.stopPropagation();
                        roiDragRef.current = {
                          id,
                          mode: 'resize',
                          startX: e.clientX,
                          startY: e.clientY,
                          orig: { ...box },
                        };
                      }}
                      title="Resize box"
                      className="absolute -bottom-1 -right-1 h-3 w-3 cursor-nwse-resize rounded-sm bg-white border border-black"
                    />
                  </div>
                );
              })}
          </div>

          <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono text-stealth-muted">
            {editing ? (
              <span className="text-amber-300">
                Drag DEALER &amp; S1–S7 boxes onto the felt cards, drag white corners to resize, then click Save ROIs.
              </span>
            ) : (
              <>
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-cyan-400" /> Table
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-emerald-400" /> OK
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-yellow-400" /> Glare
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-red-500" /> Occluded / Low
                </span>
                <span className="ml-auto text-stealth-text">
                  {debug ? `${debug.cards.length} card${debug.cards.length === 1 ? '' : 's'} (${pipWidth}px)` : 'Waiting…'}
                </span>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
