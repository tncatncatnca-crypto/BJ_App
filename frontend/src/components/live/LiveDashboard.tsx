import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ALL_SEAT_IDS } from '../../constants/countingSystems';
import { useHotkeys } from '../../hooks/useHotkeys';
import type { CountingSystemMeta, OcrAlertEvent, RoiBox, ShoeSnapshot, VisionDebugOverlay } from '../../types/blackjack';
import { CardEditPopover, type EditingCardTarget } from './CardEditPopover';
import { BetSizingBanner } from './BetSizingBanner';
import { SideBetBadges } from './SideBetBadges';
import { CountStrip } from './CountStrip';
import { OcrStatusBar } from './OcrStatusBar';
import { ManualNumpad } from './ManualNumpad';
import { computeDealerTotal, TableBoxes } from './TableBoxes';
import { TurnDecisionPanel } from './TurnDecisionPanel';
import { VisionPreviewPip } from './VisionPreviewPip';

interface LiveDashboardProps {
  snapshot: ShoeSnapshot;
  systems: CountingSystemMeta[];
  sendWsAction: (payload: Record<string, unknown>) => void;
  streamActive?: boolean;
  captureStream?: MediaStream | null;
  debugOverlay?: VisionDebugOverlay | null;
  uncertainSeats?: string[];
  pipOpen?: boolean;
  onTogglePip?: () => void;
  onSavePipRois?: (zones: Record<string, RoiBox>) => Promise<void>;
  ocrAlert?: OcrAlertEvent | null;
  onDismissAlert?: () => void;
  droppedMsg?: string | null;
  onDismissDropped?: () => void;
}

export const LiveDashboard: React.FC<LiveDashboardProps> = ({
  snapshot,
  systems,
  sendWsAction,
  streamActive = false,
  captureStream = null,
  debugOverlay = null,
  uncertainSeats = [],
  pipOpen = false,
  onTogglePip,
  onSavePipRois,
  ocrAlert = null,
  onDismissAlert,
  droppedMsg = null,
  onDismissDropped = () => {},
}) => {
  const [targetSeatId, setTargetSeatId] = useState<string>(
    snapshot.table.active_my_seat || snapshot.table.my_seats[0] || 'seat_4'
  );
  const [targetHandIndex, setTargetHandIndex] = useState<number>(
    snapshot.table.active_hand_index || 0
  );
  const [editingTarget, setEditingTarget] = useState<EditingCardTarget | null>(null);

  // Follow backend active_my_seat / active_hand_index transitions (e.g. sequential split advance, Undo, or new round)
  const prevServerFocusRef = useRef({
    seat: snapshot.table.active_my_seat,
    hand: snapshot.table.active_hand_index,
    round: snapshot.round_num,
  });

  useEffect(() => {
    const prev = prevServerFocusRef.current;
    const serverSeat = snapshot.table.active_my_seat;
    const serverHand = snapshot.table.active_hand_index;
    const serverRound = snapshot.round_num;

    if (serverRound !== prev.round) {
      setTargetHandIndex(0);
    } else if (serverSeat !== prev.seat || serverHand !== prev.hand) {
      if (serverSeat) {
        setTargetSeatId(serverSeat);
        setTargetHandIndex(serverHand);
      }
    }
    prevServerFocusRef.current = { seat: serverSeat, hand: serverHand, round: serverRound };
  }, [
    snapshot.round_num,
    snapshot.table.active_hand_index,
    snapshot.table.active_my_seat,
  ]);

  // Clamp targetHandIndex if split count shrinks after Undo / New Round
  useEffect(() => {
    if (targetSeatId === 'dealer') {
      if (targetHandIndex !== 0) setTargetHandIndex(0);
      return;
    }
    if (!ALL_SEAT_IDS.includes(targetSeatId as (typeof ALL_SEAT_IDS)[number])) {
      setTargetSeatId(snapshot.table.active_my_seat || 'seat_4');
      setTargetHandIndex(0);
      return;
    }
    const maxIdx = Math.max(0, (snapshot.table.seats[targetSeatId]?.hands.length ?? 1) - 1);
    if (targetHandIndex > maxIdx) {
      setTargetHandIndex(maxIdx);
    }
  }, [snapshot.table.active_my_seat, snapshot.table.seats, targetHandIndex, targetSeatId]);

  // Determine if the currently targeted hand is Busted (>21) or terminal Split Aces
  const targetLockReason = useMemo<string | null>(() => {
    if (targetSeatId === 'dealer') {
      const dealerTotal = computeDealerTotal(snapshot.table.dealer_cards).total;
      if (snapshot.table.dealer_busted || dealerTotal > 21) {
        return `Dealer Busted (${dealerTotal})`;
      }
      return null;
    }
    const seat = snapshot.table.seats[targetSeatId];
    const hand = seat?.hands[targetHandIndex] ?? seat?.hands[0];
    if (!hand) return null;
    if (hand.is_busted || hand.total > 21) {
      return `Hand Busted (${hand.total})`;
    }
    if (hand.is_locked) {
      return 'Split Aces 1-Card Limit';
    }
    return null;
  }, [
    snapshot.table.dealer_busted,
    snapshot.table.dealer_cards,
    snapshot.table.seats,
    targetHandIndex,
    targetSeatId,
  ]);

  const handleSelectTargetHand = useCallback(
    (seatId: string, handIndex: number) => {
      setTargetSeatId(seatId);
      setTargetHandIndex(seatId === 'dealer' ? 0 : handIndex);
      if (seatId !== 'dealer' && snapshot.table.my_seats.includes(seatId)) {
        sendWsAction({ type: 'select_hand', seat_id: seatId, hand_index: handIndex });
      }
    },
    [sendWsAction, snapshot.table.my_seats]
  );

  const handleSelectCategoryTarget = useCallback(
    (category: 'dealer' | 'my' | 'other') => {
      if (category === 'dealer') {
        setTargetSeatId('dealer');
        setTargetHandIndex(0);
        return;
      }
      if (category === 'my') {
        const myList = snapshot.table.my_seats;
        if (myList.length === 0) {
          setTargetSeatId('seat_4');
          setTargetHandIndex(0);
          return;
        }
        // If already targeting one of My Boxes and 2+ My Boxes exist, cycle to the next My Box
        if (myList.length > 1 && myList.includes(targetSeatId)) {
          const nextIdx = (myList.indexOf(targetSeatId) + 1) % myList.length;
          const nextSeat = myList[nextIdx];
          setTargetSeatId(nextSeat);
          setTargetHandIndex(0);
          sendWsAction({ type: 'select_hand', seat_id: nextSeat, hand_index: 0 });
          return;
        }
        const mySeat =
          (myList.includes(snapshot.table.active_my_seat)
            ? snapshot.table.active_my_seat
            : myList[0]) || 'seat_4';
        const hIdx = mySeat === snapshot.table.active_my_seat ? snapshot.table.active_hand_index : 0;
        setTargetSeatId(mySeat);
        setTargetHandIndex(hIdx);
        sendWsAction({ type: 'select_hand', seat_id: mySeat, hand_index: hIdx });
        return;
      }

      // 'other': cycle across occupied non-my seats or fallback to first non-my seat
      const occupiedOthers = snapshot.table.active_seats.filter(
        (s) => !snapshot.table.my_seats.includes(s)
      );
      if (occupiedOthers.length > 1 && occupiedOthers.includes(targetSeatId)) {
        const nextIdx = (occupiedOthers.indexOf(targetSeatId) + 1) % occupiedOthers.length;
        setTargetSeatId(occupiedOthers[nextIdx]);
        setTargetHandIndex(0);
        return;
      }
      const fallbackOther =
        ALL_SEAT_IDS.find((s) => !snapshot.table.my_seats.includes(s)) || 'seat_1';
      setTargetSeatId(occupiedOthers[0] || fallbackOther);
      setTargetHandIndex(0);
    },
    [
      sendWsAction,
      snapshot.table.active_hand_index,
      snapshot.table.active_my_seat,
      snapshot.table.active_seats,
      snapshot.table.my_seats,
      targetSeatId,
    ]
  );

  const handleEnterCard = useCallback(
    (rank: string, color: 'red' | 'black' | null = null) => {
      if (targetLockReason) return;
      sendWsAction({
        type: 'manual_card',
        seat_id: targetSeatId,
        hand_index: targetSeatId === 'dealer' ? 0 : targetHandIndex,
        rank,
        color,
        source: 'desktop_manual',
      });
    },
    [sendWsAction, targetHandIndex, targetLockReason, targetSeatId]
  );

  const handleUndo = useCallback(() => {
    sendWsAction({ type: 'undo_card' });
  }, [sendWsAction]);

  const handleClearRound = useCallback(() => {
    sendWsAction({ type: 'new_round' });
  }, [sendWsAction]);

  const handleNewShoe = useCallback(() => {
    sendWsAction({ type: 'new_shoe' });
  }, [sendWsAction]);

  const handleToggleActiveSeat = useCallback(
    (seatId: string) => {
      sendWsAction({ type: 'toggle_active_seat', seat_id: seatId });
    },
    [sendWsAction]
  );

  const handleToggleMyBox = useCallback(
    (seatId: string) => {
      const willBeMyBox = !snapshot.table.my_seats.includes(seatId);
      sendWsAction({ type: 'toggle_my_box', seat_id: seatId });
      if (willBeMyBox) {
        setTargetSeatId(seatId);
        setTargetHandIndex(0);
      }
    },
    [sendWsAction, snapshot.table.my_seats]
  );

  const handleAddSplit = useCallback(
    (seatId: string, sourceHandIndex = 0) => {
      setTargetSeatId(seatId);
      setTargetHandIndex(sourceHandIndex);
      if (snapshot.table.my_seats.includes(seatId)) {
        sendWsAction({ type: 'select_hand', seat_id: seatId, hand_index: sourceHandIndex });
      }
      sendWsAction({ type: 'add_split_hand', seat_id: seatId });
    },
    [sendWsAction, snapshot.table.my_seats]
  );

  const handleReplaceCard = useCallback(
    (cardId: string, newRank: string, newColor: 'red' | 'black' | null) => {
      sendWsAction({
        type: 'edit_card',
        card_event_id: cardId,
        new_rank: newRank,
        new_color: newColor,
        delete: false,
      });
      setEditingTarget(null);
    },
    [sendWsAction]
  );

  const handleDeleteCard = useCallback(
    (cardId: string) => {
      sendWsAction({
        type: 'edit_card',
        card_event_id: cardId,
        delete: true,
      });
      setEditingTarget(null);
    },
    [sendWsAction]
  );

  useHotkeys({
    enabled: editingTarget === null,
    requiresRed7Color: snapshot.requires_red_7_color,
    onCard: (rank, color) => handleEnterCard(rank, color ?? null),
    onUndo: handleUndo,
    onNewRound: handleClearRound,
    onNewShoe: handleNewShoe,
    onToggleOcrPause: () =>
      sendWsAction({
        type: snapshot.ocr_status.state === 'PAUSED' ? 'resume_ocr' : 'pause_ocr',
      }),
    onSelectTarget: handleSelectCategoryTarget,
  });

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <CountStrip
        snapshot={snapshot}
        systems={systems}
        onClearRound={handleClearRound}
        onNewShoe={handleNewShoe}
      />

      <OcrStatusBar
        snapshot={snapshot}
        streamActive={streamActive}
        alert={ocrAlert}
        droppedMsg={droppedMsg}
        pipOpen={pipOpen}
        onTogglePip={onTogglePip}
        onPause={() => sendWsAction({ type: 'pause_ocr' })}
        onResume={() => sendWsAction({ type: 'resume_ocr' })}
        onMarkMyBox={() => handleToggleMyBox(targetSeatId === 'dealer' ? 'seat_4' : targetSeatId)}
        onDismissDropped={onDismissDropped}
        onDismissAlert={onDismissAlert}
      />

      <BetSizingBanner snapshot={snapshot} />

      <SideBetBadges snapshot={snapshot} />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-7">
          <TableBoxes
            snapshot={snapshot}
            targetSeatId={targetSeatId}
            targetHandIndex={targetHandIndex}
            onSelectTargetHand={handleSelectTargetHand}
            onToggleActiveSeat={handleToggleActiveSeat}
            onToggleMyBox={handleToggleMyBox}
            onAddSplit={handleAddSplit}
            onOpenCardEdit={(target) => setEditingTarget(target)}
            uncertainSeatId={
              uncertainSeats[0] ?? ocrAlert?.seat_id ?? null
            }
          />
        </div>

        <div className="lg:col-span-5 space-y-4">
          <TurnDecisionPanel
            snapshot={snapshot}
            onSelectHand={handleSelectTargetHand}
            onAddSplit={(seatId) =>
              handleAddSplit(
                seatId,
                seatId === snapshot.table.active_my_seat ? snapshot.table.active_hand_index : 0
              )
            }
          />

          <ManualNumpad
            snapshot={snapshot}
            systems={systems}
            targetSeatId={targetSeatId}
            targetHandIndex={targetHandIndex}
            targetLockReason={targetLockReason}
            onSelectCategoryTarget={handleSelectCategoryTarget}
            onSelectExactTargetHand={handleSelectTargetHand}
            onEnterCard={handleEnterCard}
            onUndo={handleUndo}
            onClearRound={handleClearRound}
            onNewShoe={handleNewShoe}
          />
        </div>
      </div>

      {editingTarget && (
        <CardEditPopover
          target={editingTarget}
          requiresRed7Color={snapshot.requires_red_7_color}
          onReplace={handleReplaceCard}
          onDelete={handleDeleteCard}
          onClose={() => setEditingTarget(null)}
        />
      )}

      {pipOpen && captureStream && onTogglePip && (
        <VisionPreviewPip
          stream={captureStream}
          debug={debugOverlay}
          latencyMs={snapshot.ocr_status.last_latency_ms}
          onClose={onTogglePip}
          onSaveRois={onSavePipRois}
        />
      )}
    </div>
  );
};
