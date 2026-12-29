import React from 'react';
import { Eye } from 'lucide-react';
import { LiveDashboard } from '../live/LiveDashboard';
import { Card } from '../ui/primitives';
import type { CountingSystemMeta, ShoeSnapshot } from '../../types/blackjack';

interface CompanionViewProps {
  snapshot: ShoeSnapshot | null;
  systems: CountingSystemMeta[];
  sendWsAction: (payload: Record<string, unknown>) => void;
}

/**
 * Touch-first phone/tablet view. Reuses the live dashboard (counts, bet banner, seat boxes,
 * decision panel, card pad) in its single-column layout and clips any horizontal overflow.
 */
export const CompanionView: React.FC<CompanionViewProps> = ({ snapshot, systems, sendWsAction }) => {
  if (!snapshot) {
    return (
      <Card className="p-4 text-center text-sm text-stealth-muted" data-testid="companion-waiting">
        Waiting for the desktop to start a shoe…
      </Card>
    );
  }
  return (
    <div className="w-full min-w-0 overflow-x-hidden touch-manipulation" data-testid="companion-view">
      {snapshot.companion_read_only && (
        <div
          role="status"
          className="mb-3 flex items-center gap-2 rounded border border-amber-700/60 bg-amber-950/60 px-3 py-2 text-xs font-mono text-amber-200"
          data-testid="companion-readonly-banner"
        >
          <Eye className="h-4 w-4" /> Read-only: the desktop disabled input. Live updates continue.
        </div>
      )}
      <LiveDashboard snapshot={snapshot} systems={systems} sendWsAction={sendWsAction} />
    </div>
  );
};
