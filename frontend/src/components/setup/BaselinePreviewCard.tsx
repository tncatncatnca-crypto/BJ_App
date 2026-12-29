import React from 'react';
import { AlertCircle, Calculator } from 'lucide-react';
import { Badge, Card } from '../ui/primitives';
import { formatSignedDollars, formatSignedPct } from '../../constants/betRamps';
import type { BaselineMathResponse } from '../../types/blackjack';

interface BaselinePreviewCardProps {
  baseline: BaselineMathResponse | null;
  handsPerHour: number;
  loading: boolean;
  hasValidationError: boolean;
  apiError: string | null;
}

function safeFixed(val: number | undefined | null, digits = 2): string {
  if (typeof val !== 'number' || !Number.isFinite(val)) return '0.00';
  return val.toFixed(digits);
}

export const BaselinePreviewCard: React.FC<BaselinePreviewCardProps> = ({
  baseline,
  handsPerHour,
  loading,
  hasValidationError,
  apiError,
}) => {
  const safeHands = Number.isFinite(handsPerHour) && handsPerHour > 0 ? handsPerHour : 100;
  const playHandsPerHr = baseline
    ? Math.round((Math.max(0, baseline.play_rate_pct) / 100) * safeHands)
    : 0;

  const evPositive = (baseline?.ev_per_hour ?? 0) > 0;
  const rorVal = baseline?.ror_pct ?? 0;
  const rorColor =
    rorVal <= 5
      ? 'text-emerald-300'
      : rorVal <= 20
        ? 'text-amber-300'
        : 'text-rose-300';

  const countPrefix = baseline?.count_mode === 'running_count' ? 'RC' : 'TC';

  return (
    <Card className="p-5 space-y-4" data-testid="baseline-preview-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Calculator className="h-4 w-4 text-emerald-400" />
          <h2 className="text-xs font-semibold uppercase tracking-wider text-stealth-text">
            Baseline Math Preview
          </h2>
        </div>

        <div className="flex items-center gap-1.5">
          {loading && <Badge tone="neutral">Updating...</Badge>}
          {baseline && !loading && (
            <Badge tone="info">{safeFixed(baseline.compute_ms, 1)} ms</Badge>
          )}
        </div>
      </div>

      {(hasValidationError || apiError) && (
        <div
          role="alert"
          data-testid="baseline-validation-warning"
          className="flex items-start gap-2 rounded-md border border-rose-700/60 bg-rose-950/55 px-3 py-2 text-[11px] font-mono text-rose-200"
        >
          <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-rose-300" />
          <span>
            {apiError ??
              'Invalid input highlighted — preserving last valid baseline calculation.'}
          </span>
        </div>
      )}

      {!baseline ? (
        <div className="rounded-md border border-stealth-border bg-stealth-bg p-4 text-xs font-mono text-stealth-muted">
          Computing pre-shoe EV/hr and Risk of Ruin...
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs font-mono">
            <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5">
              <div className="text-stealth-muted">Base House Edge</div>
              <div
                className={`mt-0.5 text-sm font-bold ${
                  baseline.base_house_edge_pct >= 0 ? 'text-emerald-300' : 'text-stealth-text'
                }`}
                data-testid="baseline-house-edge"
              >
                {formatSignedPct(baseline.base_house_edge_pct)}
              </div>
            </div>

            <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5">
              <div className="text-stealth-muted">Expected EV / hr</div>
              <div
                className={`mt-0.5 text-sm font-bold ${
                  evPositive ? 'text-emerald-300' : 'text-rose-300'
                }`}
                data-testid="baseline-ev-hr"
              >
                {formatSignedDollars(baseline.ev_per_hour)}
              </div>
            </div>

            <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5">
              <div className="text-stealth-muted">Risk of Ruin</div>
              <div
                className={`mt-0.5 text-sm font-bold ${rorColor}`}
                data-testid="baseline-ror"
              >
                {safeFixed(baseline.ror_pct, 2)}%
              </div>
            </div>

            <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5">
              <div className="text-stealth-muted">Average Bet</div>
              <div className="mt-0.5 text-sm font-semibold text-stealth-text" data-testid="baseline-avg-bet">
                ${safeFixed(baseline.avg_bet, 2)}
              </div>
              <div className="text-[10px] text-stealth-muted">
                SD: &plusmn;${safeFixed(baseline.hourly_sd, 0)}/hr
              </div>
            </div>

            <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5 col-span-2">
              <div className="text-stealth-muted">Play Rate</div>
              <div className="mt-0.5 text-sm font-semibold text-stealth-text" data-testid="baseline-play-rate">
                {safeFixed(baseline.play_rate_pct, 1)}% ({playHandsPerHr} / {safeHands} hands/hr)
              </div>
              <div className="text-[10px] text-stealth-muted">
                EV / 100 hands: {formatSignedDollars(baseline.ev_per_100_hands)}
              </div>
            </div>
          </div>

          {/* Key Count Distribution Preview */}
          {baseline.tc_distribution.length > 0 && (
            <div className="space-y-1.5 pt-1">
              <div className="flex items-center justify-between text-[10px] font-mono uppercase tracking-wider text-stealth-muted">
                <span>{countPrefix} Frequency &amp; Player Edge</span>
                <span>{baseline.tc_distribution.length} buckets</span>
              </div>
              <div className="max-h-28 overflow-y-auto rounded border border-stealth-border bg-stealth-bg px-2.5 py-1.5 font-mono text-[11px] space-y-1">
                {baseline.tc_distribution.map((row) => {
                  const cLabel = row.count > 0 ? `+${row.count}` : `${row.count}`;
                  const pos = row.edge_pct > 0;
                  return (
                    <div
                      key={row.count}
                      className="flex items-center justify-between gap-2 border-b border-stealth-border/40 last:border-0 py-0.5"
                    >
                      <span className="text-stealth-text w-16">
                        {countPrefix} {cLabel}
                      </span>
                      <span className="text-stealth-muted">
                        Freq: {safeFixed(row.freq_pct, 1)}%
                      </span>
                      <span className={pos ? 'text-emerald-300 font-semibold' : 'text-stealth-muted'}>
                        Edge: {formatSignedPct(row.edge_pct)}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </>
      )}
    </Card>
  );
};
