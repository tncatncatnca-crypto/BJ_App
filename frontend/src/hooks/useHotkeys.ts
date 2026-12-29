import { useEffect } from 'react';

interface HotkeyHandlers {
  enabled: boolean;
  requiresRed7Color: boolean;
  onCard: (rank: string, color?: 'red' | 'black' | null) => void;
  onUndo: () => void;
  onNewRound: () => void;
  onNewShoe: () => void;
  onToggleOcrPause: () => void;
  onSelectTarget: (target: 'dealer' | 'my' | 'other') => void;
}

export function useHotkeys({
  enabled,
  requiresRed7Color,
  onCard,
  onUndo,
  onNewRound,
  onNewShoe,
  onToggleOcrPause,
  onSelectTarget,
}: HotkeyHandlers) {
  useEffect(() => {
    if (!enabled) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;

      const k = e.key;
      if (k >= '2' && k <= '9') {
        if (k === '7' && requiresRed7Color) {
          // Under Red 7, '7' defaults to Black 7 and Shift+7 or 'r' enters Red 7
          e.preventDefault();
          onCard('7', e.shiftKey ? 'red' : 'black');
          return;
        }
        e.preventDefault();
        onCard(k, null);
        return;
      }

      const lower = k.toLowerCase();
      if (lower === '0' || lower === 't') {
        e.preventDefault();
        onCard('10', null);
      } else if (lower === 'j') {
        e.preventDefault();
        onCard('J', null);
      } else if (lower === 'q') {
        e.preventDefault();
        onCard('Q', null);
      } else if (lower === 'k') {
        e.preventDefault();
        onCard('K', null);
      } else if (lower === 'a') {
        e.preventDefault();
        onCard('A', null);
      } else if (requiresRed7Color && lower === 'r' && !e.shiftKey) {
        e.preventDefault();
        onCard('7', 'red');
      } else if (requiresRed7Color && lower === 'b') {
        e.preventDefault();
        onCard('7', 'black');
      } else if (lower === 'z' || k === 'Backspace') {
        e.preventDefault();
        onUndo();
      } else if (lower === 'n') {
        e.preventDefault();
        onNewRound();
      } else if (lower === 'r' && e.shiftKey) {
        e.preventDefault();
        onNewShoe();
      } else if (k === ' ') {
        e.preventDefault();
        onToggleOcrPause();
      } else if (lower === 'd') {
        e.preventDefault();
        onSelectTarget('dealer');
      } else if (lower === 'm') {
        e.preventDefault();
        onSelectTarget('my');
      } else if (lower === 'o') {
        e.preventDefault();
        onSelectTarget('other');
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [
    enabled,
    requiresRed7Color,
    onCard,
    onUndo,
    onNewRound,
    onNewShoe,
    onToggleOcrPause,
    onSelectTarget,
  ]);
}
