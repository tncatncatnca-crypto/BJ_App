import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Delete, Lock } from 'lucide-react';
import { Button, Card } from '../ui/primitives';
import { api } from '../../services/api';

export const PIN_LENGTH = 6;

interface PinKeypadProps {
  onUnlocked: () => void;
  /** Optional PIN from a scanned QR link (?pin=123456) — submitted automatically once. */
  initialPin?: string | null;
}

export const PinKeypad: React.FC<PinKeypadProps> = ({ onUnlocked, initialPin }) => {
  const [digits, setDigits] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const autoTried = useRef(false);

  const submit = useCallback(
    async (pin: string) => {
      setBusy(true);
      setError(null);
      try {
        await api.verifyPin(pin);
        onUnlocked();
      } catch (e) {
        setError(e instanceof Error ? e.message : 'PIN check failed');
        setDigits('');
      } finally {
        setBusy(false);
      }
    },
    [onUnlocked]
  );

  useEffect(() => {
    if (initialPin && /^\d{6}$/.test(initialPin) && !autoTried.current) {
      autoTried.current = true;
      void submit(initialPin);
    }
  }, [initialPin, submit]);

  const press = (d: string) => {
    if (busy) return;
    const next = (digits + d).slice(0, PIN_LENGTH);
    setDigits(next);
    if (next.length === PIN_LENGTH) void submit(next);
  };

  return (
    <div className="mx-auto flex min-h-[70vh] w-full max-w-xs items-center" data-testid="pin-keypad">
      <Card className="w-full space-y-4 p-5">
        <div className="flex items-center justify-center gap-2 text-sm font-semibold">
          <Lock className="h-4 w-4" /> Enter 6-digit PIN
        </div>
        <div className="flex justify-center gap-2" aria-label="PIN entry" data-testid="pin-dots">
          {Array.from({ length: PIN_LENGTH }).map((_, i) => (
            <span
              key={i}
              className={`h-3 w-3 rounded-full border border-stealth-border ${
                i < digits.length ? 'bg-stealth-text' : 'bg-transparent'
              }`}
            />
          ))}
        </div>
        {error && (
          <div role="alert" className="text-center text-xs font-mono text-rose-300" data-testid="pin-error">
            {error}
          </div>
        )}
        <div className="grid grid-cols-3 gap-2">
          {['1', '2', '3', '4', '5', '6', '7', '8', '9'].map((d) => (
            <Button key={d} variant="outline" className="h-14 text-lg" disabled={busy} onClick={() => press(d)}>
              {d}
            </Button>
          ))}
          <Button variant="ghost" className="h-14" disabled={busy} onClick={() => setDigits('')}>
            Clear
          </Button>
          <Button variant="outline" className="h-14 text-lg" disabled={busy} onClick={() => press('0')}>
            0
          </Button>
          <Button
            variant="ghost"
            className="h-14"
            aria-label="Backspace"
            disabled={busy}
            onClick={() => setDigits((p) => p.slice(0, -1))}
          >
            <Delete className="h-5 w-5" />
          </Button>
        </div>
      </Card>
    </div>
  );
};
