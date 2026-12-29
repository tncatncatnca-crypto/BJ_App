import React, { useState } from 'react';
import { Button, Card, Input } from '../ui/primitives';

interface EndShoeDialogProps {
  incognito: boolean;
  onConfirm: (netPnl: number | null, notes: string) => Promise<void>;
  onCancel: () => void;
}

export const EndShoeDialog: React.FC<EndShoeDialogProps> = ({ incognito, onConfirm, onCancel }) => {
  const [pnl, setPnl] = useState('');
  const [notes, setNotes] = useState('');
  const [busy, setBusy] = useState(false);
  const pnlNum = pnl.trim() === '' ? null : Number(pnl);
  const invalid = pnlNum !== null && !Number.isFinite(pnlNum);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
      data-testid="end-shoe-dialog"
    >
      <Card className="w-full max-w-md p-5 space-y-3">
        <div className="text-sm font-semibold">End Shoe</div>
        {incognito && (
          <div className="text-xs font-mono text-amber-300" data-testid="end-shoe-incognito-note">
            No-Log / Incognito is ON — nothing from this shoe will be saved.
          </div>
        )}
        <label className="block text-xs font-mono text-stealth-muted space-y-1">
          Actual net win/loss ($)
          <Input
            type="number"
            data-testid="end-shoe-pnl"
            className={invalid ? 'border-rose-500' : ''}
            value={pnl}
            onChange={(e) => setPnl(e.target.value)}
          />
        </label>
        <label className="block text-xs font-mono text-stealth-muted space-y-1">
          Notes
          <Input
            maxLength={300}
            data-testid="end-shoe-notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        </label>
        <div className="flex justify-end gap-2 pt-1">
          <Button size="sm" variant="outline" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button
            size="sm"
            variant="primary"
            data-testid="end-shoe-confirm"
            disabled={busy || invalid}
            onClick={async () => {
              setBusy(true);
              try {
                await onConfirm(pnlNum, notes);
              } finally {
                setBusy(false);
              }
            }}
          >
            End &amp; Log Shoe
          </Button>
        </div>
      </Card>
    </div>
  );
};
