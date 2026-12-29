import React, { useCallback, useEffect, useState } from 'react';
import { ShieldOff } from 'lucide-react';
import { Badge, Button, Card } from '../ui/primitives';
import { LanSettingsBar } from './LanSettingsBar';
import { api } from '../../services/api';
import type { SessionLogRow } from '../../types/blackjack';

type Summary = {
  total_sessions: number;
  total_hands: number;
  total_theoretical_ev: number;
  total_actual_net: number;
};

interface HistoryViewProps {
  incognito: boolean;
  onToggleIncognito: (enabled: boolean) => void;
  onPresetsWiped: () => void;
}

const money = (v: number | null | undefined) =>
  v === null || v === undefined ? '—' : `${v < 0 ? '-' : ''}$${Math.abs(v).toFixed(2)}`;

export const HistoryView: React.FC<HistoryViewProps> = ({
  incognito,
  onToggleIncognito,
  onPresetsWiped,
}) => {
  const [rows, setRows] = useState<SessionLogRow[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [includePresets, setIncludePresets] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api.listSessions();
      setRows(res.items);
      setSummary(res.summary);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load history');
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const wipe = async () => {
    setBusy(true);
    try {
      await api.wipeSessions(includePresets);
      setRows([]);
      setSummary({ total_sessions: 0, total_hands: 0, total_theoretical_ev: 0, total_actual_net: 0 });
      if (includePresets) onPresetsWiped();
      setConfirming(false);
      setIncludePresets(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Wipe failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4" data-testid="history-view">
      <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5">
          <div className="text-sm font-semibold">Session History &amp; Privacy</div>
          <div className="text-xs text-stealth-muted font-mono">
            Only per-shoe summaries are stored locally — never cards or screenshots.
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant={incognito ? 'amber' : 'default'}
            data-testid="incognito-toggle"
            aria-pressed={incognito}
            onClick={() => onToggleIncognito(!incognito)}
          >
            <ShieldOff className="h-3.5 w-3.5" />
            No-Log / Incognito: {incognito ? 'ON' : 'OFF'}
          </Button>
          <Button
            size="sm"
            variant="outline"
            data-testid="wipe-history-btn"
            onClick={() => setConfirming(true)}
          >
            Wipe All History
          </Button>
        </div>
      </Card>

      <LanSettingsBar />

      {error && (
        <div role="alert" className="text-xs font-mono text-rose-300" data-testid="history-error">
          {error}
        </div>
      )}

      <div className="flex flex-wrap gap-2" data-testid="history-summary">
        <Badge>Sessions: {summary?.total_sessions ?? 0}</Badge>
        <Badge>Hands: {summary?.total_hands ?? 0}</Badge>
        <Badge>Theo EV: {money(summary?.total_theoretical_ev ?? 0)}</Badge>
        <Badge>Actual Net: {money(summary?.total_actual_net ?? 0)}</Badge>
      </div>

      <Card className="overflow-x-auto">
        <table className="w-full text-xs font-mono" data-testid="history-table">
          <thead className="text-stealth-muted text-left">
            <tr>
              <th className="p-2">Date</th>
              <th className="p-2">Ruleset</th>
              <th className="p-2">System</th>
              <th className="p-2 text-right">Hands</th>
              <th className="p-2 text-right">Theo EV</th>
              <th className="p-2 text-right">Net</th>
              <th className="p-2">Notes</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan={7} className="p-4 text-center text-stealth-muted" data-testid="history-empty">
                  No sessions logged.
                </td>
              </tr>
            )}
            {rows.map((r) => (
              <tr key={r.id} className="border-t border-stealth-border" data-testid="history-row">
                <td className="p-2">{new Date(r.started_at).toLocaleString()}</td>
                <td className="p-2">{r.ruleset_summary}</td>
                <td className="p-2">{r.counting_system}</td>
                <td className="p-2 text-right">{r.hands_played}</td>
                <td className="p-2 text-right">{money(r.theoretical_ev)}</td>
                <td className="p-2 text-right">{money(r.actual_net_pnl)}</td>
                <td className="p-2">{r.notes ?? ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {confirming && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          role="dialog"
          aria-modal="true"
          data-testid="wipe-confirm-modal"
        >
          <Card className="w-full max-w-md p-5 space-y-3">
            <div className="text-sm font-semibold text-rose-300">Wipe all history?</div>
            <div className="text-xs text-stealth-muted">
              This permanently deletes every logged session and compacts the database file.
            </div>
            <label className="flex items-center gap-2 text-xs font-mono">
              <input
                type="checkbox"
                data-testid="wipe-include-presets"
                checked={includePresets}
                onChange={(e) => setIncludePresets(e.target.checked)}
              />
              Also delete saved presets, spreads &amp; paytables
            </label>
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="outline" disabled={busy} onClick={() => setConfirming(false)}>
                Cancel
              </Button>
              <Button
                size="sm"
                variant="primary"
                data-testid="wipe-confirm-btn"
                disabled={busy}
                onClick={() => void wipe()}
              >
                Wipe permanently
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
};
