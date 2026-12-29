import React from 'react';
import { AlertOctagon, Coins, Shield, TrendingUp } from 'lucide-react';
import { Badge, Card } from '../ui/primitives';
import { formatSignedDollars, formatSignedPct } from '../../constants/betRamps';
import { formatRunningCount, formatTrueCount } from '../../constants/countingSystems';
import type { ShoeSnapshot } from '../../types/blackjack';

interface BetSizingBannerProps {
  snapshot: ShoeSnapshot;
}

export const BetSizingBanner: React.FC<BetSizingBannerProps> = ({ snapshot }) => {
  const isSitOut = snapshot.wong_action === 'SIT_OUT';
  const isRcMode = snapshot.count_mode === 'running_count';
  const metricLabel = isRcMode ? 'RC' : 'TC';
  const activeMetricVal = isRcMode
    ? formatRunningCount(snapshot.running_count)
    : formatTrueCount(snapshot.true_count);
  const thresholdLabel =
    snapshot.wong_out_threshold > 0
      ? `+${snapshot.wong_out_threshold}`
      : `${snapshot.wong_out_threshold}`;

  const activeMetricNumeric = isRcMode ? snapshot.running_count : snapshot.true_count;
  const isFloorClamped =
    !snapshot.wong_out_enabled &&
    (activeMetricNumeric <= snapshot.wong_out_threshold || snapshot.live_edge_pct < 0) &&
    snapshot.recommended_units === 1;

  const unitsDisplay = Number.isInteger(snapshot.recommended_units)
    ? `${snapshot.recommended_units}`
    : snapshot.recommended_units.toFixed(1);
  const unitWord = snapshot.recommended_units === 1 ? 'UNIT' : 'UNITS';

  if (isSitOut) {
    return (
      <Card
        data-testid="wong-sit-out-banner"
        className="border-2 border-rose-500/85 bg-rose-950/75 px-4 py-3 animate-pulse"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 font-mono">
          <div className="flex items-center gap-2.5">
            <AlertOctagon className="h-5 w-5 text-rose-300 shrink-0" />
            <div>
              <div className="text-sm sm:text-base font-extrabold tracking-wide text-rose-100">
                SIT OUT / LEAVE TABLE
              </div>
              <div className="text-xs text-rose-200/90">
                {metricLabel} ({activeMetricVal}) &le; Wong-Out threshold ({metricLabel}{' '}
                {thresholdLabel}) — Do not wager ($0)
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge tone="negative">WONG OUT ACTIVE</Badge>
            <Badge tone="neutral">Edge: {formatSignedPct(snapshot.live_edge_pct)}</Badge>
            <Badge tone="neutral">
              Rem Shoe EV: {formatSignedDollars(snapshot.remaining_shoe_ev)}
            </Badge>
          </div>
        </div>
      </Card>
    );
  }

  const positiveEdge = snapshot.live_edge_pct > 0;

  return (
    <Card
      data-testid="bet-sizing-banner"
      className={`px-4 py-3 transition-colors ${
        positiveEdge
          ? 'border-emerald-600/70 bg-emerald-950/25'
          : 'border-stealth-border bg-stealth-panel'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-4 font-mono">
        {/* Optimal Wager */}
        <div className="flex items-center gap-3">
          <Coins
            className={`h-5 w-5 shrink-0 ${
              positiveEdge ? 'text-emerald-400' : 'text-stealth-muted'
            }`}
          />
          <div>
            <div className="text-[10px] uppercase tracking-wider text-stealth-muted">
              Optimal Wager
            </div>
            <div
              className={`text-lg font-extrabold leading-tight ${
                positiveEdge ? 'text-emerald-200' : 'text-stealth-text'
              }`}
              data-testid="bet-now-readout"
            >
              BET NOW: {unitsDisplay} {unitWord} (${snapshot.recommended_bet.toFixed(0)})
            </div>
          </div>
        </div>

        {/* Live Edge % & Remaining Shoe EV */}
        <div className="flex flex-wrap items-center gap-4 text-xs">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-stealth-muted">
              Live Player Edge
            </div>
            <div
              className={`text-sm font-bold ${
                positiveEdge ? 'text-emerald-300' : 'text-rose-300'
              }`}
              data-testid="live-edge-readout"
            >
              {formatSignedPct(snapshot.live_edge_pct)}
            </div>
          </div>

          <div>
            <div className="text-[10px] uppercase tracking-wider text-stealth-muted">
              Remaining Shoe EV
            </div>
            <div
              className={`text-sm font-bold flex items-center gap-1 ${
                snapshot.remaining_shoe_ev > 0
                  ? 'text-emerald-300'
                  : snapshot.remaining_shoe_ev < 0
                    ? 'text-rose-300'
                    : 'text-stealth-text'
              }`}
              data-testid="rem-shoe-ev-readout"
            >
              <TrendingUp className="h-3.5 w-3.5" />
              {formatSignedDollars(snapshot.remaining_shoe_ev)}
            </div>
          </div>
        </div>

        {/* Wong / 1-Unit Minimum Floor Guardrail Status */}
        <div className="flex items-center gap-2">
          {snapshot.wong_out_enabled ? (
            <Badge tone="positive" data-testid="wong-status-badge">
              WONG STATUS: PLAY (Sit Out &le; {thresholdLabel})
            </Badge>
          ) : (
            <Badge
              tone={isFloorClamped ? 'info' : 'neutral'}
              data-testid="min-floor-badge"
            >
              <Shield className="h-3 w-3" />
              1-Unit Minimum Floor (${snapshot.unit_size.toFixed(0)} min)
            </Badge>
          )}
        </div>
      </div>
    </Card>
  );
};
