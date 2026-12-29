import React from 'react';
import { RotateCcw, SkipForward } from 'lucide-react';
import { Badge, Button, Card } from '../ui/primitives';
import { formatSignedPct } from '../../constants/betRamps';
import {
  findSystemMeta,
  formatRunningCount,
  formatTrueCount,
} from '../../constants/countingSystems';
import type { CountingSystemMeta, ShoeSnapshot } from '../../types/blackjack';

interface CountStripProps {
  snapshot: ShoeSnapshot;
  systems: CountingSystemMeta[];
  onClearRound: () => void;
  onNewShoe: () => void;
}

export const CountStrip: React.FC<CountStripProps> = ({
  snapshot,
  systems,
  onClearRound,
  onNewShoe,
}) => {
  const sysMeta = findSystemMeta(systems, snapshot.counting_system);
  const dealtCards = Math.max(0, snapshot.total_cards - snapshot.cards_remaining);
  const pctRemaining =
    snapshot.total_cards > 0
      ? Math.max(0, Math.min(100, (snapshot.cards_remaining / snapshot.total_cards) * 100))
      : 100;
  const cutCardMarkerPct = Math.max(15, Math.min(50, 100 - snapshot.penetration_pct));

  const rcTone =
    snapshot.running_count > 0
      ? 'text-emerald-300'
      : snapshot.running_count < 0
        ? 'text-rose-300'
        : 'text-stealth-text';

  const tcTone =
    snapshot.true_count > 0
      ? 'text-emerald-300'
      : snapshot.true_count < 0
        ? 'text-rose-300'
        : 'text-stealth-text';

  const edgeTone =
    snapshot.live_edge_pct > 0
      ? 'text-emerald-300'
      : snapshot.live_edge_pct < 0
        ? 'text-rose-300'
        : 'text-stealth-text';

  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center justify-between gap-4">
        {/* Shoe Countdown & Progress */}
        <div className="min-w-[230px] flex-1 space-y-1.5">
          <div className="flex items-center justify-between gap-2 text-xs font-mono">
            <span className="text-stealth-muted uppercase tracking-wider">Shoe Progress</span>
            <span className="text-stealth-text font-semibold" data-testid="shoe-countdown">
              {snapshot.cards_remaining}/{snapshot.total_cards} left (
              {snapshot.decks_remaining.toFixed(2)} decks)
            </span>
          </div>
          <div className="relative h-2 w-full overflow-hidden rounded-full bg-stealth-bg border border-stealth-border">
            <div
              className="h-full bg-emerald-600/80 transition-all duration-150"
              style={{ width: `${pctRemaining}%` }}
            />
            <div
              className="absolute top-0 bottom-0 w-0.5 bg-amber-400/80"
              style={{ left: `${cutCardMarkerPct}%` }}
              title={`Cut card at ${snapshot.penetration_pct}% penetration`}
            />
          </div>
          <div className="flex items-center justify-between text-[11px] font-mono text-stealth-muted">
            <span>
              Dealt: {dealtCards} · Pen: {snapshot.penetration_pct}%
            </span>
            <span>Round #{snapshot.round_num}</span>
          </div>
        </div>

        {/* Live RC, TC & Edge Readouts */}
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="rounded-md border border-stealth-border bg-stealth-bg px-3.5 py-2 text-center min-w-[88px]">
            <div className="text-[10px] font-mono uppercase tracking-wider text-stealth-muted">
              Running (RC)
            </div>
            <div
              className={`text-xl font-mono font-bold leading-tight ${rcTone}`}
              data-testid="rc-value"
            >
              {formatRunningCount(snapshot.running_count)}
            </div>
          </div>

          <div className="rounded-md border border-stealth-border bg-stealth-bg px-3.5 py-2 text-center min-w-[88px]">
            <div className="text-[10px] font-mono uppercase tracking-wider text-stealth-muted">
              True (TC)
            </div>
            <div
              className={`text-xl font-mono font-bold leading-tight ${tcTone}`}
              data-testid="tc-value"
            >
              {formatTrueCount(snapshot.true_count)}
            </div>
          </div>

          <div className="rounded-md border border-stealth-border bg-stealth-bg px-3.5 py-2 text-center min-w-[92px]">
            <div className="text-[10px] font-mono uppercase tracking-wider text-stealth-muted">
              Edge
            </div>
            <div
              className={`text-xl font-mono font-bold leading-tight ${edgeTone}`}
              data-testid="strip-edge-value"
            >
              {formatSignedPct(snapshot.live_edge_pct)}
            </div>
          </div>
        </div>

        {/* System Badge & Round / Shoe Controls */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-col items-end mr-1">
            <Badge tone="info">{sysMeta.name}</Badge>
            <span className="mt-0.5 text-[10px] font-mono text-stealth-muted">
              {snapshot.count_mode === 'true_count' ? 'TC Mode' : 'RC Mode'}
            </span>
          </div>

          <Button
            size="sm"
            variant="outline"
            onClick={onClearRound}
            title="Clear current round boxes while preserving shoe count (Hotkey: N)"
          >
            <SkipForward className="h-3.5 w-3.5" />
            Clear Round (N)
          </Button>

          <Button
            size="sm"
            variant="amber"
            onClick={onNewShoe}
            title="Reset to full fresh shoe and initial running count (Hotkey: Shift+R)"
            data-testid="new-shoe-btn"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            New Shoe (Shift+R)
          </Button>
        </div>
      </div>
    </Card>
  );
};
