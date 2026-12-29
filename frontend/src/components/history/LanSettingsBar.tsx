import React, { useCallback, useEffect, useState } from 'react';
import { QrCode, RefreshCw, Wifi } from 'lucide-react';
import { QRCodeSVG } from 'qrcode.react';
import { Badge, Button, Card } from '../ui/primitives';
import { api } from '../../services/api';
import type { AuthStatusResponse } from '../../types/blackjack';

export const LanSettingsBar: React.FC = () => {
  const [status, setStatus] = useState<AuthStatusResponse | null>(null);
  const [showQr, setShowQr] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await api.authStatus());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load LAN settings');
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const configure = async (payload: { enabled: boolean; rotate?: boolean }) => {
    setBusy(true);
    try {
      await api.configurePin(payload);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'PIN update failed');
    } finally {
      setBusy(false);
    }
  };

  const enabled = Boolean(status?.pin_enabled);
  return (
    <Card className="p-4 space-y-2" data-testid="lan-settings-bar">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Wifi className="h-4 w-4" /> LAN Companion
          </div>
          <div className="text-xs font-mono text-stealth-muted" data-testid="lan-url">
            {status?.lan_url ?? '—'}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant={enabled ? 'amber' : 'default'}
            aria-pressed={enabled}
            disabled={busy || !status?.is_localhost}
            data-testid="lan-pin-toggle"
            onClick={() => void configure({ enabled: !enabled })}
          >
            LAN PIN Protection: {enabled ? 'ON' : 'OFF'}
          </Button>
          {enabled && (
            <>
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                data-testid="lan-pin-rotate"
                onClick={() => void configure({ enabled: true, rotate: true })}
              >
                <RefreshCw className="h-3.5 w-3.5" /> Rotate PIN
              </Button>
              <Button size="sm" variant="outline" data-testid="lan-show-qr" onClick={() => setShowQr(true)}>
                <QrCode className="h-3.5 w-3.5" /> Show QR
              </Button>
            </>
          )}
        </div>
      </div>
      {error && (
        <div role="alert" className="text-xs font-mono text-rose-300">
          {error}
        </div>
      )}

      {showQr && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          role="dialog"
          aria-modal="true"
          data-testid="lan-qr-modal"
        >
          <Card className="w-full max-w-sm space-y-3 p-5 text-center">
            <div className="text-sm font-semibold">Scan on phone / tablet (same Wi-Fi)</div>
            {status?.qr_url ? (
              <div className="mx-auto inline-block rounded bg-white p-3">
                <QRCodeSVG value={status.qr_url} size={192} />
              </div>
            ) : (
              <div className="text-xs text-stealth-muted">Rotate the PIN to generate a QR code.</div>
            )}
            <div className="font-mono text-xs break-all">{status?.lan_url}</div>
            <div className="flex items-center justify-center gap-2">
              <Badge tone="warn">PIN</Badge>
              <span className="font-mono text-lg tracking-widest" data-testid="lan-current-pin">
                {status?.current_pin ?? '— rotate to show —'}
              </span>
            </div>
            <Button size="sm" variant="outline" onClick={() => setShowQr(false)}>
              Close
            </Button>
          </Card>
        </div>
      )}
    </Card>
  );
};
