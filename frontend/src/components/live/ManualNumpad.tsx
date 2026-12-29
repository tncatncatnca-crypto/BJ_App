import React from 'react';
import { Lock, RotateCcw, SkipForward, Undo2 } from 'lucide-react';
import { Badge, Button, Card, Select } from '../ui/primitives';
import {
  ALL_SEAT_IDS,
  VALID_RANKS,
  findSystemMeta,
  formatSeatLabel,
  formatTagValue,
} from '../../constants/countingSystems';
import type { CountingSystemMeta, ShoeSnapshot } from '../../types/blackjack';

interface ManualNumpadProps {
  snapshot: ShoeSnapshot;
  systems: CountingSystemMeta[];
  targetSeatId: string;
  targetHandIndex: number;
  targetLockReason: string | null;
  onSelectCategoryTarget: (category: 'dealer' | 'my' | 'other') => void;
  onSelectExactTargetHand: (seatId: string, handIndex: number) => void;
  onEnterCard: (rank: string, color?: 'red' | 'black' | null) => void;
  onUndo: () => void;
  onClearRound: () => void;
  onNewShoe: () => void;
}

export const ManualNumpad: React.FC<ManualNumpadProps> = ({
  snapshot,
  systems,
  targetSeatId,
  targetHandIndex,
  targetLockReason,
  onSelectCategoryTarget,
  onSelectExactTargetHand,
  onEnterCard,
  onUndo,
  onClearRound,
  onNewShoe,
}) => {
  const leftOf = (rank: string): number => snapshot.rank_counts?.[rank] ?? 1;
  const sysMeta = findSystemMeta(systems, snapshot.counting_system);
  const { my_seats, seats } = snapshot.table;

  const isDealerTarget = targetSeatId === 'dealer';
  const isMyTarget = !isDealerTarget && my_seats.includes(targetSeatId);
  const isOtherTarget = !isDealerTarget && !isMyTarget;

  const targetSeatHands = !isDealerTarget ? seats[targetSeatId]?.hands ?? [] : [];
  const targetBadgeText =
    !isDealerTarget && targetSeatHands.length > 1
      ? `${formatSeatLabel(targetSeatId)} · H${targetHandIndex + 1}/${targetSeatHands.length}`
      : formatSeatLabel(targetSeatId);

  const isLocked = Boolean(targetLockReason);

  return (
    <Card className="p-4 space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-stealth-text">
            Manual Card Pad &amp; Hotkeys
          </h2>
          <p className="text-[11px] text-stealth-muted">
            Click rank or press <code className="font-mono">2–9, 0/T, J, Q, K, A</code> on keyboard.
          </p>
        </div>
        <Badge tone={isLocked ? 'negative' : 'warn'}>Target: {targetBadgeText}</Badge>
      </div>

      {/* Target Mode Strip */}
      <div className="space-y-2">
        <div className="grid grid-cols-3 gap-2">
          <Button
            size="sm"
            variant={isDealerTarget ? 'primary' : 'default'}
            data-testid="target-dealer-btn"
            onClick={() => onSelectCategoryTarget('dealer')}
          >
            Dealer (D)
          </Button>
          <Button
            size="sm"
            variant={isMyTarget ? 'primary' : 'default'}
            data-testid="target-my-btn"
            onClick={() => onSelectCategoryTarget('my')}
            title={
              my_seats.length > 1
                ? 'Press M repeatedly to cycle across your marked My Boxes'
                : 'Target My Box'
            }
          >
            My Box{my_seats.length > 1 ? ` (${my_seats.length})` : ''} (M)
          </Button>
          <Button
            size="sm"
            variant={isOtherTarget ? 'primary' : 'default'}
            data-testid="target-other-btn"
            onClick={() => onSelectCategoryTarget('other')}
          >
            Other Seat (O)
          </Button>
        </div>

        {/* Multi-Box Quick Pills when 2+ My Boxes are marked */}
        {my_seats.length > 1 && (
          <div className="flex flex-wrap items-center gap-1.5 text-xs font-mono">
            <span className="text-stealth-muted">My Boxes:</span>
            {my_seats.map((sId) => (
              <Button
                key={sId}
                size="xs"
                variant={targetSeatId === sId ? 'primary' : 'outline'}
                onClick={() => onSelectExactTargetHand(sId, 0)}
              >
                {formatSeatLabel(sId)}
              </Button>
            ))}
          </div>
        )}

        {/* Exact Seat Dropdown for direct seat targeting */}
        <div className="flex items-center gap-2 text-xs font-mono">
          <span className="text-stealth-muted shrink-0">Direct Box:</span>
          <Select
            value={targetSeatId}
            onChange={(e) => onSelectExactTargetHand(e.target.value, 0)}
            className="text-xs font-mono py-1"
            aria-label="Target box selector"
          >
            <option value="dealer">Dealer</option>
            {ALL_SEAT_IDS.map((seatId) => {
              const isMy = my_seats.includes(seatId);
              return (
                <option key={seatId} value={seatId}>
                  {formatSeatLabel(seatId)} {isMy ? '(MY BOX)' : '(Other)'}
                </option>
              );
            })}
          </Select>
        </div>
      </div>

      {/* Bust / Terminal Hand Lock Notice */}
      {targetLockReason && (
        <div
          role="status"
          data-testid="hand-locked-banner"
          className="flex items-start gap-2 rounded-md border border-rose-700/60 bg-rose-950/60 px-3 py-2 text-xs font-mono text-rose-200"
        >
          <Lock className="h-3.5 w-3.5 shrink-0 mt-0.5 text-rose-300" />
          <span>
            <strong>{targetLockReason}</strong> — Further card entry is locked for this hand. Use{' '}
            <strong>Undo (Z)</strong>, click a card to edit/remove, switch target box/hand, or{' '}
            <strong>Clear Round (N)</strong>.
          </span>
        </div>
      )}

      {/* Clickable Rank Numpad (2-A, splitting 7 into Red/Black 7 when Red 7 is active) */}
      <div className="grid grid-cols-4 sm:grid-cols-5 gap-2" data-testid="rank-numpad">
        {VALID_RANKS.map((rank) => {
          if (rank === '7' && snapshot.requires_red_7_color) {
            return (
              <React.Fragment key="numpad-red-black-7">
                <button
                  type="button"
                  disabled={isLocked || leftOf('7') <= 0}
                  data-testid="pad-btn-red-7"
                  onClick={() => onEnterCard('7', 'red')}
                  className="flex flex-col items-center justify-center rounded-md border border-rose-600/60 bg-rose-950/60 hover:bg-rose-900/70 disabled:opacity-35 disabled:pointer-events-none px-2 py-2.5 font-mono transition-colors select-none"
                >
                  <span className="text-xs font-bold text-rose-100">Red 7 (+1)</span>
                  <span className="text-[10px] text-rose-300">{leftOf('7') <= 0 ? '0 left' : 'Key: R'}</span>
                </button>
                <button
                  type="button"
                  disabled={isLocked || leftOf('7') <= 0}
                  data-testid="pad-btn-black-7"
                  onClick={() => onEnterCard('7', 'black')}
                  className="flex flex-col items-center justify-center rounded-md border border-stealth-border bg-stealth-elevated hover:bg-[#1e2736] disabled:opacity-35 disabled:pointer-events-none px-2 py-2.5 font-mono transition-colors select-none"
                >
                  <span className="text-xs font-bold text-stealth-text">Black 7 (0)</span>
                  <span className="text-[10px] text-stealth-muted">{leftOf('7') <= 0 ? '0 left' : 'Key: 7 / B'}</span>
                </button>
              </React.Fragment>
            );
          }

          const tag = sysMeta.tags[rank] ?? 0;
          const tagTone =
            tag > 0
              ? 'text-emerald-300'
              : tag < 0
                ? 'text-rose-300'
                : 'text-stealth-muted';

          return (
            <button
              key={rank}
              type="button"
              disabled={isLocked || leftOf(rank) <= 0}
              data-testid={`pad-btn-${rank}`}
              onClick={() => onEnterCard(rank, null)}
              className="flex flex-col items-center justify-center rounded-md border border-stealth-border bg-stealth-elevated hover:bg-[#1e2736] active:bg-emerald-950/50 disabled:opacity-35 disabled:pointer-events-none px-2 py-2.5 font-mono transition-colors select-none"
            >
              <span className="text-base font-bold text-stealth-text">{rank}</span>
              <span className={`text-[10px] ${tagTone}`}>
                {leftOf(rank) <= 0 ? '0 left' : formatTagValue(tag)}
              </span>
            </button>
          );
        })}
      </div>

      {/* Undo & Round/Shoe Recovery Actions */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2 border-t border-stealth-border">
        <Button
          size="sm"
          variant="default"
          disabled={!snapshot.can_undo}
          onClick={onUndo}
          data-testid="undo-card-btn"
        >
          <Undo2 className="h-3.5 w-3.5" />
          Undo (Z)
        </Button>

        <Button
          size="sm"
          variant="outline"
          onClick={onClearRound}
          data-testid="clear-round-btn"
        >
          <SkipForward className="h-3.5 w-3.5" />
          Clear Round (N)
        </Button>

        <Button
          size="sm"
          variant="amber"
          onClick={onNewShoe}
        >
          <RotateCcw className="h-3.5 w-3.5" />
          New Shoe (Shift+R)
        </Button>
      </div>
    </Card>
  );
};
