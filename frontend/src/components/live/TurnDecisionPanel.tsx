import React from 'react';
import { ArrowRight, GitBranch, Zap } from 'lucide-react';
import { Badge, Button, Card } from '../ui/primitives';
import { formatSeatLabel } from '../../constants/countingSystems';
import type { ShoeSnapshot } from '../../types/blackjack';

interface TurnDecisionPanelProps {
  snapshot: ShoeSnapshot;
  onSelectHand: (seatId: string, handIndex: number) => void;
  onAddSplit: (seatId: string) => void;
}

function decisionBannerClasses(action: string): string {
  switch (action) {
    case 'STAND':
      return 'border-amber-500/70 bg-amber-950/50 text-amber-200';
    case 'HIT':
      return 'border-sky-500/70 bg-sky-950/50 text-sky-200';
    case 'DOUBLE':
      return 'border-emerald-500/80 bg-emerald-950/60 text-emerald-200';
    case 'SPLIT':
      return 'border-indigo-500/80 bg-indigo-950/60 text-indigo-200';
    case 'SURRENDER':
      return 'border-rose-500/70 bg-rose-950/60 text-rose-200';
    case 'BUST':
      return 'border-rose-700/70 bg-rose-950/80 text-rose-300';
    default:
      return 'border-stealth-border bg-stealth-elevated text-stealth-text';
  }
}

export const TurnDecisionPanel: React.FC<TurnDecisionPanelProps> = ({
  snapshot,
  onSelectHand,
  onAddSplit,
}) => {
  const { my_seats, active_my_seat, active_hand_index, seats, dealer_cards } = snapshot.table;
  const decision = snapshot.decision;

  const focusedSeatId =
    decision?.seat_id ||
    (my_seats.includes(active_my_seat) ? active_my_seat : my_seats[0]) ||
    '';
  const focusedSeat = focusedSeatId ? seats[focusedSeatId] : undefined;
  const seatHands = focusedSeat?.hands ?? [];
  const focusedHandIdx = Math.min(
    decision?.hand_index ?? active_hand_index,
    Math.max(0, seatHands.length - 1)
  );
  const focusedHand = seatHands[focusedHandIdx];

  const isEnhc = snapshot.rules?.peek_rule === 'enhc';
  const maxSplits = snapshot.rules?.max_split_hands ?? 4;

  return (
    <Card className="p-4 space-y-3.5" data-testid="turn-decision-panel">
      {/* Header & Active Rule / Multi-Box Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Zap className="h-4 w-4 text-emerald-400" />
          <h2 className="text-sm font-semibold text-stealth-text">
            Turn Decision
            {focusedSeatId && (
              <span className="ml-1.5 font-mono text-xs text-stealth-muted">
                ({formatSeatLabel(focusedSeatId)} — Hand {focusedHandIdx + 1}/
                {Math.max(1, seatHands.length)})
              </span>
            )}
          </h2>
        </div>

        <div className="flex items-center gap-1.5">
          {isEnhc && <Badge tone="warn">ENHC Active</Badge>}
          <Badge tone="neutral">{snapshot.ruleset_summary}</Badge>
        </div>
      </div>

      {/* Multi-Box Quick Focus Pills when 2+ My Boxes are active */}
      {my_seats.length > 1 && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <span className="text-[11px] font-mono text-stealth-muted mr-1">My Boxes:</span>
          {my_seats.map((sId) => {
            const isSelected = sId === focusedSeatId;
            const sHands = seats[sId]?.hands ?? [];
            const cardCount = sHands.reduce((acc, h) => acc + h.cards.length, 0);
            return (
              <Button
                key={sId}
                size="xs"
                variant={isSelected ? 'primary' : 'default'}
                data-testid={`decision-box-pill-${sId}`}
                onClick={() => onSelectHand(sId, 0)}
              >
                {formatSeatLabel(sId)} ({cardCount}c)
              </Button>
            );
          })}
        </div>
      )}

      {/* Sequential Split Sub-Hand Switcher + [+ Add Split] */}
      {focusedSeatId && (seatHands.length > 1 || focusedHand?.can_split) && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-stealth-border bg-stealth-bg px-3 py-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {seatHands.map((h) => (
              <Button
                key={h.hand_index}
                size="xs"
                variant={h.hand_index === focusedHandIdx ? 'primary' : 'outline'}
                data-testid={`split-hand-pill-${h.hand_index}`}
                onClick={() => onSelectHand(focusedSeatId, h.hand_index)}
              >
                Hand {h.hand_index + 1}/{seatHands.length}
                {h.cards.length > 0 ? ` (${h.total > 21 ? 'BUST' : h.total})` : ''}
              </Button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            {focusedHand?.can_split && (
              <Button
                size="xs"
                variant="amber"
                data-testid="add-split-btn"
                onClick={() => onAddSplit(focusedSeatId)}
                title={`Split pair into sequential sub-hands (max ${maxSplits})`}
              >
                <GitBranch className="h-3.5 w-3.5" />+ Add Split
              </Button>
            )}
            {seatHands.length > 1 && focusedHandIdx + 1 < seatHands.length && (
              <Button
                size="xs"
                variant="outline"
                data-testid="next-split-hand-btn"
                onClick={() => onSelectHand(focusedSeatId, focusedHandIdx + 1)}
              >
                Next Hand ({focusedHandIdx + 2}/{seatHands.length})
                <ArrowRight className="h-3 w-3" />
              </Button>
            )}
          </div>
        </div>
      )}

      {/* Decision Output Body */}
      {my_seats.length === 0 ? (
        <div className="rounded-md border border-stealth-border bg-stealth-bg p-3.5 text-xs font-mono text-stealth-muted">
          No &ldquo;My Box&rdquo; marked — click <strong>Mark My Box</strong> on one or more seats to
          enable live turn decisions.
        </div>
      ) : !decision ? (
        <div className="rounded-md border border-stealth-border bg-stealth-bg p-3.5 text-xs font-mono text-stealth-muted">
          {dealer_cards.length === 0
            ? 'Waiting for Dealer upcard and 2+ cards in My Box...'
            : `Waiting for 2+ cards in ${formatSeatLabel(focusedSeatId)}${
                seatHands.length > 1 ? ` (Hand ${focusedHandIdx + 1}/${seatHands.length})` : ''
              }...`}
        </div>
      ) : (
        <div className="space-y-3">
          {/* Hand Matchup & Basic Strategy vs Active Index */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs font-mono">
            <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5">
              <div className="text-stealth-muted">Matchup</div>
              <div className="mt-0.5 font-semibold text-stealth-text">
                {decision.is_soft ? `Soft ${decision.player_total}` : decision.player_total} (
                {decision.player_cards.join(', ')}) vs Dealer {decision.dealer_upcard}
              </div>
            </div>

            <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5">
              <div className="text-stealth-muted">Basic Strategy</div>
              <div
                className="mt-0.5 font-semibold text-stealth-text"
                data-testid="basic-strategy-action"
              >
                {decision.basic_strategy}
              </div>
            </div>
          </div>

          {/* Active Index Rule Row */}
          <div
            className={`rounded-md border px-3 py-2 text-xs font-mono ${
              decision.deviation_active
                ? 'border-amber-600/70 bg-amber-950/35 text-amber-200'
                : 'border-stealth-border bg-stealth-bg text-stealth-muted'
            }`}
            data-testid="active-index-row"
          >
            <span className="uppercase tracking-wider text-[10px] mr-2">Active Index:</span>
            {decision.deviation_active && decision.deviation_rule ? (
              <span className="font-semibold text-amber-100">{decision.deviation_rule}</span>
            ) : decision.deviation_rule ? (
              <span className="text-stealth-text">{decision.deviation_rule}</span>
            ) : (
              <span>None (Basic Strategy applies)</span>
            )}
          </div>

          {/* Highlighted Final Decision Banner */}
          <div
            className={`rounded-md border-2 px-4 py-3 text-center font-mono transition-colors ${decisionBannerClasses(
              decision.final_decision
            )}`}
            data-testid="final-decision-banner"
          >
            <div className="text-[10px] uppercase tracking-widest opacity-80">
              Final Decision
            </div>
            <div className="mt-0.5 text-xl font-extrabold tracking-wide">
              {decision.final_decision === 'BUST'
                ? `HAND BUSTED (${decision.player_total})`
                : decision.final_decision}
            </div>
          </div>
        </div>
      )}
    </Card>
  );
};
