import React from 'react';
import { Badge, Card } from '../ui/primitives';
import type { ShoeSnapshot, SideBetLiveMetric } from '../../types/blackjack';

const BETS: Array<{ key: 'insurance' | 'twenty_one_plus_three' | 'perfect_pairs'; label: string }> = [
  { key: 'insurance', label: 'Insurance' },
  { key: 'twenty_one_plus_three', label: '21+3' },
  { key: 'perfect_pairs', label: 'Perfect Pairs' },
];

export const SideBetBadges: React.FC<{ snapshot: ShoeSnapshot }> = ({ snapshot }) => {
  const sb = snapshot.side_bets;
  if (!sb) return null;
  return (
    <Card className="px-4 py-2.5 flex flex-wrap items-center gap-x-6 gap-y-2" data-testid="side-bet-badges">
      <span className="text-xs font-semibold uppercase tracking-wider text-stealth-muted">
        Side Bets
      </span>
      {BETS.map(({ key, label }) => {
        const m: SideBetLiveMetric = sb[key];
        const positive = m.status === '+EV BET';
        return (
          <div key={key} className="flex items-center gap-2" data-testid={`side-bet-${key}`}>
            <span className="text-xs font-mono text-stealth-text">{label}</span>
            <Badge tone={positive ? 'positive' : m.status === 'DISABLED' ? 'warn' : 'neutral'}>
              {m.status}
            </Badge>
            <span className="text-[11px] font-mono text-stealth-muted">
              {m.ev_pct >= 0 ? '+' : ''}
              {m.ev_pct.toFixed(2)}%
            </span>
          </div>
        );
      })}
    </Card>
  );
};
