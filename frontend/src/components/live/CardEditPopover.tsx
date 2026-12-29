import React, { useEffect } from 'react';
import { Trash2, X } from 'lucide-react';
import { Button, Card } from '../ui/primitives';
import { VALID_RANKS } from '../../constants/countingSystems';
import type { CardItem } from '../../types/blackjack';

export interface EditingCardTarget {
  card: CardItem;
  seatLabel: string;
}

interface CardEditPopoverProps {
  target: EditingCardTarget;
  requiresRed7Color: boolean;
  onReplace: (cardId: string, newRank: string, newColor: 'red' | 'black' | null) => void;
  onDelete: (cardId: string) => void;
  onClose: () => void;
}

export const CardEditPopover: React.FC<CardEditPopoverProps> = ({
  target,
  requiresRed7Color,
  onReplace,
  onDelete,
  onClose,
}) => {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const currentDesc =
    target.card.rank === '7' && target.card.color
      ? `${target.card.color === 'red' ? 'Red' : 'Black'} 7`
      : target.card.rank;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4"
      onClick={onClose}
    >
      <Card
        className="w-full max-w-sm p-4 space-y-3.5 border-stealth-border bg-stealth-panel shadow-xl"
        onClick={(e) => e.stopPropagation()}
        data-testid="card-edit-popover"
      >
        <div className="flex items-center justify-between gap-2">
          <div>
            <div className="text-xs font-mono text-stealth-muted">{target.seatLabel}</div>
            <div className="text-sm font-semibold text-stealth-text">
              Edit Card in Place:{' '}
              <span className="font-mono text-emerald-300">[{currentDesc}]</span>
            </div>
          </div>
          <Button size="xs" variant="ghost" onClick={onClose} aria-label="Close card editor">
            <X className="h-4 w-4" />
          </Button>
        </div>

        <div className="text-[11px] text-stealth-muted">
          Select replacement rank to recalculate RC, TC, and remaining cards in place:
        </div>

        <div className="grid grid-cols-4 gap-1.5 font-mono">
          {VALID_RANKS.map((rank) => {
            if (rank === '7' && requiresRed7Color) {
              return (
                <React.Fragment key="edit-red-black-7">
                  <Button
                    size="sm"
                    variant="danger"
                    className="font-mono text-xs"
                    onClick={() => onReplace(target.card.id, '7', 'red')}
                  >
                    Red 7 (+1)
                  </Button>
                  <Button
                    size="sm"
                    variant="default"
                    className="font-mono text-xs"
                    onClick={() => onReplace(target.card.id, '7', 'black')}
                  >
                    Blk 7 (0)
                  </Button>
                </React.Fragment>
              );
            }
            const isSame = target.card.rank === rank && !requiresRed7Color;
            return (
              <Button
                key={rank}
                size="sm"
                variant={isSame ? 'primary' : 'default'}
                className="font-mono"
                onClick={() => onReplace(target.card.id, rank, null)}
              >
                {rank}
              </Button>
            );
          })}
        </div>

        <div className="flex items-center justify-between pt-2 border-t border-stealth-border">
          <Button
            size="sm"
            variant="danger"
            onClick={() => onDelete(target.card.id)}
          >
            <Trash2 className="h-3.5 w-3.5" />
            Remove Card
          </Button>
          <Button size="sm" variant="ghost" onClick={onClose}>
            Cancel (Esc)
          </Button>
        </div>
      </Card>
    </div>
  );
};
