import React from 'react';
import { Crosshair, GitBranch, Lock, Star } from 'lucide-react';
import { Badge, Button, Card } from '../ui/primitives';
import { ALL_SEAT_IDS, formatSeatLabel } from '../../constants/countingSystems';
import type { CardItem, HandState, ShoeSnapshot } from '../../types/blackjack';
import type { EditingCardTarget } from './CardEditPopover';

interface TableBoxesProps {
  snapshot: ShoeSnapshot;
  targetSeatId: string;
  targetHandIndex: number;
  onSelectTargetHand: (seatId: string, handIndex: number) => void;
  onToggleActiveSeat: (seatId: string) => void;
  onToggleMyBox: (seatId: string) => void;
  onAddSplit: (seatId: string, sourceHandIndex: number) => void;
  onOpenCardEdit: (target: EditingCardTarget) => void;
  uncertainSeatId?: string | null;
}

export function computeDealerTotal(cards: CardItem[]): { total: number; label: string | null } {
  if (cards.length === 0) return { total: 0, label: null };
  let total = 0;
  let aces = 0;
  for (const c of cards) {
    if (c.rank === 'A') {
      total += 11;
      aces += 1;
    } else if (['10', 'J', 'Q', 'K'].includes(c.rank)) {
      total += 10;
    } else {
      total += Number(c.rank) || 0;
    }
  }
  while (total > 21 && aces > 0) {
    total -= 10;
    aces -= 1;
  }
  const isSoft = aces > 0 && total <= 21;
  if (total > 21) return { total, label: `BUST (${total})` };
  return { total, label: isSoft ? `Soft ${total}` : `${total}` };
}

function formatHandTotal(hand: HandState, isSplitSeat: boolean): string | null {
  if (hand.cards.length === 0) return null;
  if (hand.total > 21) return `BUST (${hand.total})`;
  if (!isSplitSeat && hand.cards.length === 2 && hand.total === 21) return 'BJ 21';
  return hand.is_soft ? `Soft ${hand.total}` : `${hand.total}`;
}

const SUIT_GLYPH: Record<string, string> = { S: '♠', H: '♥', D: '♦', C: '♣' };

const CardBadgeButton: React.FC<{
  card: CardItem;
  seatLabel: string;
  onEdit: (target: EditingCardTarget) => void;
}> = ({ card, seatLabel, onEdit }) => {
  const isRed7 = card.rank === '7' && card.color === 'red';
  const isBlack7 = card.rank === '7' && card.color === 'black';
  const suitGlyph = card.suit ? SUIT_GLYPH[card.suit] ?? '' : '';
  const isRed = card.color === 'red' || card.suit === 'H' || card.suit === 'D';

  return (
    <button
      type="button"
      data-testid={`card-badge-${card.id}`}
      title="Click to replace or delete this card in place"
      onClick={(e) => {
        e.stopPropagation();
        onEdit({ card, seatLabel });
      }}
      className={`inline-flex items-center gap-0.5 rounded border px-2.5 py-1 font-mono text-sm font-bold transition-colors ${
        isRed7
          ? 'border-rose-500/70 bg-rose-950/70 text-rose-200 hover:bg-rose-900/80'
          : 'border-stealth-border bg-stealth-elevated text-stealth-text hover:border-emerald-500/60 hover:bg-[#1f2937]'
      }`}
    >
      <span>{card.rank}</span>
      {suitGlyph && (
        <span className={isRed ? 'text-rose-400' : 'text-slate-300'}>{suitGlyph}</span>
      )}
      {!suitGlyph && isRed7 && <span className="text-[10px] font-normal text-rose-300">R</span>}
      {!suitGlyph && isBlack7 && <span className="text-[10px] font-normal text-stealth-muted">B</span>}
    </button>
  );
};

export const TableBoxes: React.FC<TableBoxesProps> = ({
  snapshot,
  targetSeatId,
  targetHandIndex,
  onSelectTargetHand,
  onToggleActiveSeat,
  onToggleMyBox,
  onAddSplit,
  onOpenCardEdit,
  uncertainSeatId = null,
}) => {
  const { dealer_cards, seats, my_seats } = snapshot.table;
  const dealerInfo = computeDealerTotal(dealer_cards);
  const dealerBusted = Boolean(snapshot.table.dealer_busted) || dealerInfo.total > 21;
  const isDealerTarget = targetSeatId === 'dealer';

  const occupiedSeatIds = ALL_SEAT_IDS.filter((id) => seats[id]?.is_occupied);

  return (
    <Card className="p-4 space-y-4">
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-stealth-text">
              Active Table Boxes
            </h2>
            <p className="text-[11px] text-stealth-muted">
              Toggle multiple <strong>My Boxes</strong> below; click any hand to target or any card
              to edit in place.
            </p>
          </div>
          <Badge tone="neutral">My Boxes: {my_seats.length}</Badge>
        </div>

        {/* 7-Seat Table & Multi-Box Toggle Bars */}
        <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span className="text-[11px] font-mono text-stealth-muted">Active Seats:</span>
            <div className="flex flex-wrap items-center gap-1">
              {ALL_SEAT_IDS.map((seatId) => {
                const seat = seats[seatId];
                const occupied = Boolean(seat?.is_occupied);
                const num = seatId.replace('seat_', '');
                return (
                  <button
                    key={`occ-${seatId}`}
                    type="button"
                    title={`Toggle Seat ${num} occupied on table`}
                    onClick={() => onToggleActiveSeat(seatId)}
                    className={`rounded border px-2 py-0.5 text-xs font-mono transition-colors ${
                      occupied
                        ? 'border-sky-600/60 bg-stealth-elevated text-stealth-text'
                        : 'border-stealth-border bg-stealth-bg text-stealth-muted/60 hover:text-stealth-text'
                    }`}
                  >
                    S{num}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1.5 border-t border-stealth-border/60">
            <span className="text-[11px] font-mono text-stealth-muted">
              Mark My Box(es):
            </span>
            <div className="flex flex-wrap items-center gap-1">
              {ALL_SEAT_IDS.map((seatId) => {
                const isMy = my_seats.includes(seatId);
                const num = seatId.replace('seat_', '');
                return (
                  <button
                    key={`my-${seatId}`}
                    type="button"
                    data-testid={`quick-my-box-${seatId}`}
                    title={`Toggle Seat ${num} as My Box (supports multiple boxes simultaneously)`}
                    onClick={() => onToggleMyBox(seatId)}
                    className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-xs font-mono transition-colors ${
                      isMy
                        ? 'border-emerald-500/80 bg-emerald-950/70 text-emerald-200 font-semibold'
                        : 'border-stealth-border bg-stealth-bg text-stealth-muted/70 hover:text-stealth-text'
                    }`}
                  >
                    <Star className="h-2.5 w-2.5" />
                    S{num}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Dealer Box */}
      <div
        role="button"
        tabIndex={0}
        data-testid="box-dealer"
        data-uncertain={uncertainSeatId === 'dealer' ? 'true' : undefined}
        onClick={() => onSelectTargetHand('dealer', 0)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') onSelectTargetHand('dealer', 0);
        }}
        className={`rounded-md border p-3 transition-colors cursor-pointer ${
          uncertainSeatId === 'dealer'
            ? 'border-amber-400 bg-amber-900/40 ring-2 ring-amber-400/70'
            : isDealerTarget
            ? 'border-amber-500/80 bg-amber-950/20'
            : 'border-stealth-border bg-stealth-bg hover:border-stealth-muted/50'
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="text-xs font-mono font-semibold uppercase tracking-wider text-stealth-text">
              Dealer
            </span>
            {isDealerTarget && (
              <Badge tone="warn">
                <Crosshair className="h-3 w-3" />
                TARGET
              </Badge>
            )}
            {dealerBusted && (
              <Badge tone="negative">
                <Lock className="h-3 w-3" />
                BUST LOCKED
              </Badge>
            )}
          </div>
          {dealerInfo.label && (
            <span
              className={`text-xs font-mono font-semibold ${
                dealerBusted ? 'text-rose-300' : 'text-stealth-muted'
              }`}
            >
              Total: {dealerInfo.label}
            </span>
          )}
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-1.5 min-h-[34px]">
          {dealer_cards.length === 0 ? (
            <span className="text-xs font-mono text-stealth-muted/60">
              No dealer cards dealt
            </span>
          ) : (
            dealer_cards.map((c) => (
              <CardBadgeButton
                key={c.id}
                card={c}
                seatLabel="Dealer"
                onEdit={onOpenCardEdit}
              />
            ))
          )}
        </div>
      </div>

      {/* Occupied Player Seat Boxes */}
      <div className="space-y-2.5">
        {occupiedSeatIds.map((seatId) => {
          const seat = seats[seatId];
          if (!seat) return null;
          const isSeatTargeted = targetSeatId === seatId;
          const label = formatSeatLabel(seatId);
          const isSplitSeat = seat.hands.length > 1;

          return (
            <div
              key={seatId}
              data-testid={`box-${seatId}`}
              data-uncertain={uncertainSeatId === seatId ? 'true' : undefined}
              onClick={() => onSelectTargetHand(seatId, 0)}
              className={`rounded-md border p-3 transition-colors cursor-pointer ${
                uncertainSeatId === seatId
                  ? 'border-amber-400 bg-amber-900/40 ring-2 ring-amber-400/70'
                  : isSeatTargeted
                  ? 'border-emerald-500/90 bg-emerald-950/20'
                  : seat.is_my_box
                    ? 'border-emerald-700/50 bg-stealth-bg hover:border-emerald-500/60'
                    : 'border-stealth-border bg-stealth-bg hover:border-stealth-muted/50'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-semibold text-stealth-text">
                    {label}
                  </span>
                  {seat.is_my_box ? (
                    <Badge tone="positive">MY BOX</Badge>
                  ) : (
                    <Badge tone="neutral">Other</Badge>
                  )}
                  {isSeatTargeted && !isSplitSeat && (
                    <Badge tone="warn">
                      <Crosshair className="h-3 w-3" />
                      TARGET
                    </Badge>
                  )}
                </div>

                <div className="flex items-center gap-1.5">
                  <Button
                    size="xs"
                    variant={seat.is_my_box ? 'primary' : 'outline'}
                    data-testid={`mark-my-box-${seatId}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      onToggleMyBox(seatId);
                    }}
                  >
                    <Star className="h-3 w-3" />
                    {seat.is_my_box ? 'My Box ✓' : 'Mark My Box'}
                  </Button>
                </div>
              </div>

              <div className="mt-2 space-y-2">
                {seat.hands.map((hand) => {
                  const handTotal = formatHandTotal(hand, isSplitSeat);
                  const handBusted = Boolean(hand.is_busted) || hand.total > 21;
                  const handLocked = Boolean(hand.is_locked) || handBusted;
                  const isThisHandTargeted =
                    isSeatTargeted && targetHandIndex === hand.hand_index;
                  const showActiveSubHand = isSplitSeat && (hand.is_active || isThisHandTargeted);

                  return (
                    <div
                      key={hand.hand_index}
                      data-testid={`subhand-${seatId}-${hand.hand_index}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectTargetHand(seatId, hand.hand_index);
                      }}
                      className={`rounded border px-2.5 py-2 transition-colors ${
                        showActiveSubHand
                          ? 'border-emerald-500/70 bg-emerald-950/30'
                          : isSplitSeat
                            ? 'border-stealth-border/80 bg-stealth-panel/60 hover:border-stealth-muted/60'
                            : 'border-transparent px-0 py-0'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 min-h-[32px]">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {isSplitSeat && (
                            <Badge tone={showActiveSubHand ? 'positive' : 'neutral'}>
                              Hand {hand.hand_index + 1}/{seat.hands.length}
                              {showActiveSubHand ? ' · ACTIVE' : ''}
                            </Badge>
                          )}

                          {hand.cards.length === 0 ? (
                            <span className="text-xs font-mono text-stealth-muted/60">
                              Empty hand
                            </span>
                          ) : (
                            hand.cards.map((c) => (
                              <CardBadgeButton
                                key={c.id}
                                card={c}
                                seatLabel={
                                  isSplitSeat
                                    ? `${label} (Hand ${hand.hand_index + 1}/${seat.hands.length})`
                                    : label
                                }
                                onEdit={onOpenCardEdit}
                              />
                            ))
                          )}

                          {hand.can_split && (
                            <Button
                              size="xs"
                              variant="amber"
                              data-testid={`split-btn-${seatId}-${hand.hand_index}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                onAddSplit(seatId, hand.hand_index);
                              }}
                            >
                              <GitBranch className="h-3 w-3" />+ Add Split
                            </Button>
                          )}
                        </div>

                        <div className="flex items-center gap-1.5">
                          {handLocked && (
                            <Badge tone={handBusted ? 'negative' : 'warn'}>
                              <Lock className="h-3 w-3" />
                              {handBusted ? 'BUST LOCKED' : '1-CARD ACE'}
                            </Badge>
                          )}
                          {handTotal && (
                            <span
                              className={`text-xs font-mono font-semibold ${
                                handBusted ? 'text-rose-300' : 'text-stealth-text'
                              }`}
                            >
                              Total: {handTotal}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
};
