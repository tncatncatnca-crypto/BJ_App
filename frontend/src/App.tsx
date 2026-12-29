import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, Eye, EyeOff, Server, Smartphone } from 'lucide-react';
import { LiveDashboard } from './components/live/LiveDashboard';
import { PreShoeSetup } from './components/setup/PreShoeSetup';
import { PresetBar } from './components/setup/PresetBar';
import { HistoryView } from './components/history/HistoryView';
import { CompanionView } from './components/companion/CompanionView';
import { PinKeypad } from './components/companion/PinKeypad';
import { CalibrationOverlay, type FrameAckInfo } from './components/calibration/CalibrationOverlay';
import { VisionCaptureService } from './services/visionCapture';
import { EndShoeDialog } from './components/live/EndShoeDialog';
import { ChatDrawer } from './components/chat/ChatDrawer';
import { Badge, Button } from './components/ui/primitives';
import {
  getDefaultBetRamp,
  getDefaultWongThreshold,
  getSystemCountMode,
  validateBaselineInputs,
} from './constants/betRamps';
import { DEFAULT_COUNTING_SYSTEMS } from './constants/countingSystems';
import { DEFAULT_SIDE_BET_CONFIG, sideBetConfigHasErrors } from './constants/sideBets';
import { api, setStoredLanToken } from './services/api';
import { SessionSocketClient } from './services/sessionSocket';
import type {
  BaselineMathResponse,
  CountingSystemId,
  CountingSystemMeta,
  OcrAlertEvent,
  RoiCalibration,
  RuleConfig,
  RulePreset,
  ShoeSnapshot,
  SideBetConfig,
  SideBetThresholdsResponse,
} from './types/blackjack';

type ActiveView = 'setup' | 'live' | 'history';
type ConnectionState = 'checking' | 'healthy' | 'disconnected';

const MAX_BACKOFF_MS = 3000;

export function nextBackoffDelayMs(currentMs: number): number {
  return Math.min(MAX_BACKOFF_MS, Math.round(currentMs * 1.5));
}

const DEFAULT_RULE_CONFIG: RuleConfig = {
  decks: 6,
  penetration_pct: 75,
  h17: false,
  das: true,
  late_surrender: false,
  bj_payout: '3:2',
  peek_rule: 'us_peek',
  rsa: false,
  max_split_hands: 4,
  counting_system: 'hi_lo',
  bankroll: 10000,
  unit_size: 25,
  hands_per_hour: 100,
  wong_out_enabled: true,
  wong_out_threshold: -2,
  bet_ramp: getDefaultBetRamp('hi_lo', 6),
};

export function isBrowserLoopbackHost(hostname: string): boolean {
  const h = hostname.trim().toLowerCase().replace(/^\[|\]$/g, '');
  return h === 'localhost' || h === '127.0.0.1' || h === '::1' || h.startsWith('127.');
}

export function playOcrChime(): void {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = 660;
    gain.gain.value = 0.05;
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.18);
    osc.onended = () => void ctx.close();
  } catch {
    // audio unavailable
  }
}

const App: React.FC = () => {
  const [view, setView] = useState<ActiveView>('setup');
  const [connState, setConnState] = useState<ConnectionState>('checking');
  const [systems, setSystems] = useState<CountingSystemMeta[]>(DEFAULT_COUNTING_SYSTEMS);

  // Pre-Shoe Setup classic rules, bankroll, penetration, and bet spread
  const [rules, setRules] = useState<RuleConfig>(DEFAULT_RULE_CONFIG);
  const [sideBets, setSideBets] = useState<SideBetConfig>(DEFAULT_SIDE_BET_CONFIG);
  const [sideBetThresholds, setSideBetThresholds] = useState<SideBetThresholdsResponse | null>(null);
  const [baseline, setBaseline] = useState<BaselineMathResponse | null>(null);
  const [baselineLoading, setBaselineLoading] = useState<boolean>(false);
  const [baselineApiError, setBaselineApiError] = useState<string | null>(null);
  const [presets, setPresets] = useState<RulePreset[]>([]);
  const [presetId, setPresetId] = useState<string | null>(null);
  const [presetBusy, setPresetBusy] = useState(false);
  const [presetMsg, setPresetMsg] = useState<string | null>(null);
  const [incognitoPref, setIncognitoPref] = useState(false);
  const [endingShoe, setEndingShoe] = useState(false);
  const [startingShoe, setStartingShoe] = useState<boolean>(false);
  const [setupError, setSetupError] = useState<string | null>(null);

  // Authoritative Live Shoe Snapshot synced via /ws/session
  const [snapshot, setSnapshot] = useState<ShoeSnapshot | null>(null);
  const socketRef = useRef<SessionSocketClient | null>(null);

  // Vision / OCR (Task 8)
  const visionRef = useRef<VisionCaptureService | null>(null);
  const [nickname, setNickname] = useState('');
  const [calibrations, setCalibrations] = useState<RoiCalibration[]>([]);
  const [calId, setCalId] = useState('cal-evo-1080p');
  const [calOpen, setCalOpen] = useState(false);
  const [captureStream, setCaptureStream] = useState<MediaStream | null>(null);
  const [lastAck, setLastAck] = useState<FrameAckInfo | null>(null);
  const [ocrAlert, setOcrAlert] = useState<OcrAlertEvent | null>(null);
  const [pipOpen, setPipOpen] = useState<boolean>(false);
  const [droppedMsg, setDroppedMsg] = useState<string | null>(null);
  const [captureError, setCaptureError] = useState<string | null>(null);

  // Companion mode is only enabled when explicitly requested via /companion, ?mode=companion, or ?companion=1
  const browserIsLoopback = useMemo(() => isBrowserLoopbackHost(window.location.hostname), []);
  const initialPin = useMemo(() => new URLSearchParams(window.location.search).get('pin'), []);
  const forceCompanion = useMemo(() => {
    const params = new URLSearchParams(window.location.search);
    const path = window.location.pathname.replace(/\/+$/, '').toLowerCase();
    return (
      path === '/companion' ||
      params.get('mode') === 'companion' ||
      params.get('companion') === '1'
    );
  }, []);
  const [gate, setGate] = useState<'checking' | 'locked' | 'open'>(() =>
    !forceCompanion ? 'open' : 'checking'
  );
  const isCompanion = forceCompanion;

  useEffect(() => {
    let cancelled = false;
    api
      .authStatus()
      .then((st) => {
        if (cancelled) return;
        const resolvedLocal = browserIsLoopback || Boolean(st.is_localhost);
        setGate(!forceCompanion || resolvedLocal || st.authenticated ? 'open' : 'locked');
      })
      .catch(() => {
        if (!cancelled) setGate('open'); // backend down: normal reconnect UX takes over
      });
    return () => {
      cancelled = true;
    };
  }, [browserIsLoopback, forceCompanion]);

  const handlePinUnlocked = useCallback(() => {
    // Remove ?pin= from the address bar so the PIN is not left in history
    if (window.location.search.includes('pin=')) {
      window.history.replaceState(null, '', window.location.pathname);
    }
    setGate('open');
  }, []);

  const validation = useMemo(() => validateBaselineInputs(rules), [rules]);

  const handleChangeRules = useCallback((patch: Partial<RuleConfig>) => {
    setRules((prev) => ({ ...prev, ...patch }));
  }, []);

  // Switch bet spread & Wong threshold cleanly when switching between TC and RC systems (or KO <-> Red 7)
  const handleSelectSystem = useCallback((nextSystem: CountingSystemId) => {
    setRules((prev) => {
      const prevMode = getSystemCountMode(prev.counting_system);
      const nextMode = getSystemCountMode(nextSystem);
      const needsRampSwitch =
        prevMode !== nextMode || nextMode === 'running_count' || prevMode === 'running_count';
      if (!needsRampSwitch) {
        return { ...prev, counting_system: nextSystem };
      }
      return {
        ...prev,
        counting_system: nextSystem,
        bet_ramp: getDefaultBetRamp(nextSystem, prev.decks),
        wong_out_threshold: getDefaultWongThreshold(nextSystem, prev.decks),
      };
    });
  }, []);

  const handleSelectDecks = useCallback((nextDecks: 4 | 6 | 8) => {
    setRules((prev) => {
      // Under unbalanced Running Count systems (KO / Red 7), IRC & key counts shift with deck count
      if (getSystemCountMode(prev.counting_system) === 'running_count') {
        return {
          ...prev,
          decks: nextDecks,
          bet_ramp: getDefaultBetRamp(prev.counting_system, nextDecks),
          wong_out_threshold: getDefaultWongThreshold(prev.counting_system, nextDecks),
        };
      }
      return { ...prev, decks: nextDecks };
    });
  }, []);

  const handleResetDefaultRamp = useCallback(() => {
    setRules((prev) => ({
      ...prev,
      bet_ramp: getDefaultBetRamp(prev.counting_system, prev.decks),
      wong_out_threshold: getDefaultWongThreshold(prev.counting_system, prev.decks),
    }));
  }, []);

  // Instant pre-shoe baseline EV/hr & RoR calculation (< 50 ms) whenever valid setup inputs change
  useEffect(() => {
    if (validation.hasErrors) {
      // Preserve last valid baseline without NaN crashes when inline validation catches an error
      setBaselineLoading(false);
      return;
    }

    let cancelled = false;
    setBaselineLoading(true);
    setBaselineApiError(null);

    const timer = window.setTimeout(() => {
      api
        .fetchBaselineMath(rules)
        .then((res) => {
          if (cancelled) return;
          setBaseline(res);
          setBaselineLoading(false);
          setBaselineApiError(null);
          setConnState('healthy');
        })
        .catch((err: Error & { status?: number }) => {
          if (cancelled) return;
          setBaselineLoading(false);
          if (err?.status === 422) {
            setBaselineApiError(err.message);
          }
        });
    }, 30);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [rules, validation.hasErrors, connState]);

  // Load counting system metadata on startup
  useEffect(() => {
    let active = true;
    api
      .getSystems()
      .then((res) => {
        if (active && Array.isArray(res.systems) && res.systems.length > 0) {
          setSystems(res.systems);
        }
      })
      .catch(() => {
        // Fallback DEFAULT_COUNTING_SYSTEMS remains active while reconnecting
      });
    return () => {
      active = false;
    };
  }, [connState]);

  // Persistent /ws/session connection with auto-reconnect (0.5s -> 3s backoff)
  useEffect(() => {
    if (gate !== 'open') return;
    const client = new SessionSocketClient(isCompanion ? 'companion' : 'desktop', {
      onState: (snap) => {
        setSnapshot(snap);
        setConnState('healthy');
      },
      onOcrAlert: (alert) => {
        setOcrAlert(alert);
        playOcrChime();
      },
      onStatusChange: (connected) => {
        setConnState(connected ? 'healthy' : 'disconnected');
      },
      onUnauthorized: () => {
        setStoredLanToken(null);
        if (!browserIsLoopback || forceCompanion) {
          setGate('locked');
        }
      },
    });
    socketRef.current = client;
    client.connect();

    return () => {
      client.disconnect();
      socketRef.current = null;
    };
  }, [gate, isCompanion]);

  // Periodic lightweight /api/health probe to confirm HTTP + WS liveness
  useEffect(() => {
    let cancelled = false;
    let timer: number | null = null;
    let backoff = 500;

    const poll = async () => {
      try {
        const res = await api.health(2000);
        if (cancelled) return;
        if (res.status === 'ok') {
          setConnState('healthy');
          backoff = 500;
          timer = window.setTimeout(poll, 4000);
          return;
        }
        throw new Error('Unhealthy status');
      } catch {
        if (cancelled) return;
        setConnState('disconnected');
        const wait = backoff;
        backoff = nextBackoffDelayMs(backoff);
        timer = window.setTimeout(poll, wait);
      }
    };

    void poll();
    return () => {
      cancelled = true;
      if (timer !== null) window.clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    if (connState !== 'healthy' || sideBetConfigHasErrors(sideBets)) return;
    let cancelled = false;
    api
      .computeSideBetThresholds({
        decks: rules.decks,
        perfect_pairs: sideBets.perfect_pairs,
        twenty_one_plus_three: sideBets.twenty_one_plus_three,
      })
      .then((res) => {
        if (!cancelled) setSideBetThresholds(res);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [rules.decks, sideBets, connState]);

  const refreshPresets = useCallback(async () => {
    try {
      const res = await api.listRulePresets();
      setPresets(res.items);
      return res.items;
    } catch {
      return [] as RulePreset[];
    }
  }, []);

  useEffect(() => {
    if (connState === 'healthy') void refreshPresets();
  }, [connState, refreshPresets]);

  const handleSelectPreset = useCallback(
    async (id: string | null) => {
      setPresetId(id);
      setPresetMsg(null);
      if (!id) return;
      const p = presets.find((x) => x.id === id);
      if (!p) return;
      if (p.player_nickname) setNickname(p.player_nickname);
      try {
        const [spreads, paytables] = await Promise.all([api.listSpreads(), api.listSideBets()]);
        const spread = spreads.items.find((x) => x.id === p.bet_spread_id);
        const pt = paytables.items.find((x) => x.id === p.side_bet_paytable_id);
        setRules({
          decks: p.decks,
          penetration_pct: p.penetration_pct,
          h17: p.h17,
          das: p.das,
          late_surrender: p.late_surrender,
          bj_payout: p.bj_payout,
          peek_rule: p.peek_rule,
          rsa: p.rsa,
          max_split_hands: p.max_split_hands,
          counting_system: p.counting_system,
          bankroll: p.bankroll,
          unit_size: p.unit_size,
          hands_per_hour: p.hands_per_hour,
          wong_out_enabled: p.wong_out_enabled,
          wong_out_threshold: p.wong_out_threshold,
          bet_ramp: spread?.ramp ?? getDefaultBetRamp(p.counting_system, p.decks),
        });
        if (pt) {
          setSideBets({
            studio: pt.studio_preset,
            perfect_pairs: pt.perfect_pairs,
            twenty_one_plus_three: pt.twenty_one_plus_three,
            insurance_enabled: pt.insurance_enabled,
          });
        }
        setPresetMsg(`Loaded "${p.name}"`);
      } catch (e) {
        setPresetMsg(e instanceof Error ? e.message : 'Failed to load preset');
      }
    },
    [presets]
  );

  const persistPreset = useCallback(
    async (name: string, existing: RulePreset | null) => {
      if (validation.hasErrors || sideBetConfigHasErrors(sideBets)) {
        setPresetMsg('Fix invalid inputs before saving.');
        return;
      }
      setPresetBusy(true);
      try {
        const spread = await api.saveSpread(
          {
            name: `${name} spread`,
            count_mode: getSystemCountMode(rules.counting_system),
            ramp: rules.bet_ramp,
          },
          existing?.bet_spread_id ?? undefined
        );
        const pt = await api.saveSideBet(
          {
            name: `${name} paytable`,
            studio_preset: sideBets.studio,
            perfect_pairs: sideBets.perfect_pairs,
            twenty_one_plus_three: sideBets.twenty_one_plus_three,
            insurance_enabled: sideBets.insurance_enabled,
            is_default: false,
          },
          existing?.side_bet_paytable_id ?? undefined
        );
        const { bet_ramp: _ramp, ...ruleFields } = rules;
        const saved = await api.saveRulePreset(
          {
            ...ruleFields,
            name,
            player_nickname: nickname || existing?.player_nickname || '',
            bet_spread_id: spread.id,
            side_bet_paytable_id: pt.id,
          },
          existing?.id
        );
        await refreshPresets();
        setPresetId(saved.id);
        setPresetMsg(`Saved "${name}"`);
      } catch (e) {
        setPresetMsg(e instanceof Error ? e.message : 'Save failed');
      } finally {
        setPresetBusy(false);
      }
    },
    [rules, sideBets, validation.hasErrors, refreshPresets, nickname]
  );

  const handleDeletePreset = useCallback(async () => {
    if (!presetId) return;
    setPresetBusy(true);
    try {
      await api.deleteRulePreset(presetId);
      setPresetId(null);
      await refreshPresets();
      setPresetMsg('Preset deleted');
    } catch (e) {
      setPresetMsg(e instanceof Error ? e.message : 'Delete failed');
    } finally {
      setPresetBusy(false);
    }
  }, [presetId, refreshPresets]);

  const handleToggleIncognito = useCallback((enabled: boolean) => {
    setIncognitoPref(enabled);
    socketRef.current?.send({ type: 'set_incognito', enabled });
  }, []);

  const handleEndShoe = useCallback(
    async (netPnl: number | null, notes: string) => {
      await api.endShoe({ shoe_id: snapshot?.shoe_id, actual_net_pnl: netPnl, notes });
      setEndingShoe(false);
      setView('history');
    },
    [snapshot?.shoe_id]
  );

  const handleStartShoe = useCallback(async () => {
    if (validation.hasErrors || sideBetConfigHasErrors(sideBets)) return;
    setStartingShoe(true);
    setSetupError(null);
    try {
      const payload: Record<string, unknown> = {
        incognito: incognitoPref,
        decks: rules.decks,
        penetration_pct: rules.penetration_pct,
        h17: rules.h17,
        das: rules.das,
        late_surrender: rules.late_surrender,
        bj_payout: rules.bj_payout,
        peek_rule: rules.peek_rule,
        rsa: rules.rsa,
        max_split_hands: rules.max_split_hands,
        counting_system: rules.counting_system,
        bankroll: rules.bankroll,
        unit_size: rules.unit_size,
        hands_per_hour: rules.hands_per_hour,
        wong_out_enabled: rules.wong_out_enabled,
        wong_out_threshold: rules.wong_out_threshold,
        bet_ramp: rules.bet_ramp,
        perfect_pairs: sideBets.perfect_pairs,
        twenty_one_plus_three: sideBets.twenty_one_plus_three,
        insurance_enabled: sideBets.insurance_enabled,
        player_nickname: nickname,
        calibration_id: calId,
      };
      if (snapshot?.table.active_seats?.length) {
        payload.active_seats = snapshot.table.active_seats;
      }
      if (snapshot?.table.my_seats?.length) {
        payload.my_seats = snapshot.table.my_seats;
      }
      const res = await api.startShoe(payload);
      setSnapshot(res.snapshot);
      setConnState('healthy');
      setView('live');
    } catch (err) {
      setSetupError(
        err instanceof Error
          ? err.message
          : 'Could not start live shoe — verify FastAPI backend is running.'
      );
    } finally {
      setStartingShoe(false);
    }
  }, [rules, sideBets, incognitoPref, snapshot?.table.active_seats, snapshot?.table.my_seats, validation.hasErrors]);

  const getVision = useCallback((): VisionCaptureService => {
    if (!visionRef.current) {
      visionRef.current = new VisionCaptureService({
        onStreamStarted: (stream) => {
          setCaptureStream(stream);
          setDroppedMsg(null);
          setCaptureError(null);
        },
        onStreamEnded: (reason) => {
          setCaptureStream(null);
          setLastAck(null);
          setDroppedMsg(reason);
          socketRef.current?.send({ type: 'pause_ocr' });
        },
        onFrameAck: (ack) => {
          setLastAck(ack as unknown as FrameAckInfo);
          const autoNick = ack.auto_calibration?.detected_nickname;
          if (autoNick) {
            setNickname((cur) => cur || autoNick);
          }
        },
        onError: (msg) => setCaptureError(msg),
      });
    }
    return visionRef.current;
  }, []);

  useEffect(() => {
    return () => {
      visionRef.current?.stop('Screen capture closed.');
    };
  }, []);

  const openCalibration = useCallback(async () => {
    try {
      const res = await api.listCalibrations();
      setCalibrations(res.items);
      if (res.items.length && !res.items.some((c) => c.id === calId)) setCalId(res.items[0].id);
    } catch {
      setCaptureError('Could not load ROI calibrations.');
    }
    setCalOpen(true);
  }, [calId]);

  const sendWsAction = useCallback((payload: Record<string, unknown>) => {
    socketRef.current?.send(payload);
  }, []);

  const isHealthy = connState === 'healthy';
  const isDisconnected = connState === 'disconnected';

  if (gate === 'checking' || gate === 'locked' || isCompanion) {
    return (
      <div
        className="min-h-screen w-full overflow-x-hidden bg-stealth-bg text-stealth-text flex flex-col"
        data-testid="companion-shell"
      >
        <header className="border-b border-stealth-border bg-stealth-panel/95 px-3 py-2">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Smartphone className="h-4 w-4 text-stealth-muted" /> BJ Companion
            </div>
            {gate === 'open' && (
              <Badge tone={isHealthy ? 'positive' : isDisconnected ? 'negative' : 'neutral'} data-testid="health-badge">
                {isHealthy ? 'Live' : isDisconnected ? 'Reconnecting…' : 'Connecting…'}
              </Badge>
            )}
          </div>
        </header>
        <main className="flex-1 min-w-0 p-3">
          {gate === 'checking' ? (
            <div className="text-center text-sm text-stealth-muted">Connecting…</div>
          ) : gate === 'locked' ? (
            <PinKeypad onUnlocked={handlePinUnlocked} initialPin={initialPin} />
          ) : (
            <CompanionView snapshot={snapshot} systems={systems} sendWsAction={sendWsAction} />
          )}
        </main>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-stealth-bg text-stealth-text flex flex-col">
      {/* Top Stealth Navigation & Connection Bar */}
      <header className="border-b border-stealth-border bg-stealth-panel/95 px-4 py-2.5">
        <div className="mx-auto max-w-6xl flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-4">
            <div className="flex items-center gap-2">
              <Server className="h-4 w-4 text-stealth-muted" />
              <span className="text-sm font-semibold tracking-tight text-stealth-text">
                BJ Assistant
              </span>
            </div>

            <nav className="flex items-center gap-1" aria-label="Primary navigation">
              <Button
                size="sm"
                variant={view === 'setup' ? 'primary' : 'ghost'}
                data-testid="nav-setup"
                onClick={() => setView('setup')}
              >
                Setup
              </Button>
              <Button
                size="sm"
                variant={view === 'live' ? 'primary' : 'ghost'}
                data-testid="nav-live"
                disabled={!snapshot}
                onClick={() => setView('live')}
              >
                Live Shoe
              </Button>
              <Button
                size="sm"
                variant={view === 'history' ? 'primary' : 'ghost'}
                data-testid="nav-history"
                onClick={() => setView('history')}
              >
                History
              </Button>
              {snapshot && (
                <Button
                  size="sm"
                  variant="ghost"
                  data-testid="nav-end-shoe"
                  onClick={() => setEndingShoe(true)}
                >
                  End Shoe
                </Button>
              )}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            {(snapshot?.incognito ?? incognitoPref) && (
              <Badge tone="warn" data-testid="incognito-badge">
                Incognito
              </Badge>
            )}
            <Badge tone="neutral" data-testid="companion-count">
              <Smartphone className="h-3.5 w-3.5" />
              Companions: {snapshot?.connected_companions ?? 0}
            </Badge>
            <Button
              size="sm"
              variant={snapshot?.companion_read_only ? 'amber' : 'ghost'}
              aria-pressed={Boolean(snapshot?.companion_read_only)}
              data-testid="companion-readonly-toggle"
              onClick={() =>
                sendWsAction({
                  type: 'set_companion_read_only',
                  read_only: !snapshot?.companion_read_only,
                })
              }
            >
              {snapshot?.companion_read_only ? (
                <EyeOff className="h-3.5 w-3.5" />
              ) : (
                <Eye className="h-3.5 w-3.5" />
              )}
              Read-Only Companion: {snapshot?.companion_read_only ? 'ON' : 'OFF'}
            </Button>
            {isHealthy && (
              <Badge tone="positive" data-testid="health-badge">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Connected / Healthy
              </Badge>
            )}
            {connState === 'checking' && (
              <Badge tone="neutral" data-testid="health-badge">
                <Activity className="h-3.5 w-3.5 animate-pulse" />
                Connecting...
              </Badge>
            )}
            {isDisconnected && (
              <Badge
                tone="negative"
                className="px-2.5 py-1 text-xs font-semibold tracking-wide animate-pulse"
                data-testid="health-badge"
              >
                <AlertTriangle className="h-3.5 w-3.5" />
                DISCONNECTED — Reconnecting...
              </Badge>
            )}
          </div>
        </div>
      </header>

      {/* High-Visibility Disconnected Banner (DESIGN Section 7) */}
      {isDisconnected && (
        <div
          role="alert"
          className="border-b border-rose-700/60 bg-rose-950/85 px-4 py-2 text-rose-200"
        >
          <div className="mx-auto max-w-6xl text-xs font-mono">
            DISCONNECTED — Reconnecting to FastAPI (/ws/session &amp; /api/health)... Visible
            counts preserved read-only until reconnected.
          </div>
        </div>
      )}

      {/* Active Workspace View */}
      <main className="flex-1 p-4 sm:p-6">
        {view === 'history' ? (
          <HistoryView
            incognito={snapshot?.incognito ?? incognitoPref}
            onToggleIncognito={handleToggleIncognito}
            onPresetsWiped={() => {
              setPresetId(null);
              void refreshPresets();
            }}
          />
        ) : view === 'setup' || !snapshot ? (
          <div className="mx-auto w-full max-w-6xl space-y-4">
          <PresetBar
            presets={presets}
            selectedId={presetId}
            busy={presetBusy}
            message={presetMsg}
            canSave={!validation.hasErrors && !sideBetConfigHasErrors(sideBets)}
            onSelect={(id) => void handleSelectPreset(id)}
            onSave={() => {
              const cur = presets.find((x) => x.id === presetId) ?? null;
              if (cur) void persistPreset(cur.name, cur);
            }}
            onSaveAs={(name) => void persistPreset(name, null)}
            onDelete={() => void handleDeletePreset()}
          />
          <PreShoeSetup
            rules={rules}
            systems={systems}
            baseline={baseline}
            baselineLoading={baselineLoading}
            baselineApiError={baselineApiError}
            validation={validation}
            starting={startingShoe}
            errorMsg={setupError}
            onChangeRules={handleChangeRules}
            onSelectSystem={handleSelectSystem}
            onSelectDecks={handleSelectDecks}
            onResetDefaultRamp={handleResetDefaultRamp}
            sideBets={sideBets}
            sideBetThresholds={sideBetThresholds}
            onChangeSideBets={setSideBets}
            onStartShoe={() => void handleStartShoe()}
            nickname={nickname}
            onNicknameChange={setNickname}
            onOpenCalibration={() => void openCalibration()}
          />
          </div>
        ) : (
          <LiveDashboard
            snapshot={snapshot}
            systems={systems}
            sendWsAction={sendWsAction}
            streamActive={captureStream !== null}
            captureStream={captureStream}
            debugOverlay={lastAck?.debug ?? null}
            uncertainSeats={lastAck?.uncertain_seats ?? []}
            pipOpen={pipOpen}
            onTogglePip={() => {
              setPipOpen((prev) => {
                const next = !prev;
                visionRef.current?.setDebug(next);
                return next;
              });
            }}
            onSavePipRois={async (zones) => {
              const list = calibrations.length ? calibrations : (await api.listCalibrations()).items;
              const base = list.find((c) => c.id === calId) ?? list[0];
              if (!base) return;
              const updatedSeats = base.seats_roi.map((s) => {
                const nextCards = zones[s.seat_id] ?? s.cards_roi;
                return {
                  ...s,
                  cards_roi: nextCards,
                  nickname_roi: {
                    ...s.nickname_roi,
                    x: nextCards.x,
                    y: Math.min(0.96, Number((nextCards.y + nextCards.h + 0.005).toFixed(4))),
                    w: nextCards.w,
                  },
                };
              });
              const payload = {
                name: base.is_default ? `${base.name} (custom)` : base.name,
                studio: base.studio,
                ref_width: lastAck?.debug?.frame_w ?? base.ref_width,
                ref_height: lastAck?.debug?.frame_h ?? base.ref_height,
                viewport: lastAck?.debug?.viewport ?? base.viewport ?? undefined,
                dealer_roi: zones.dealer ?? base.dealer_roi,
                dealer_digital_roi: base.dealer_digital_roi ?? undefined,
                seats_roi: updatedSeats,
                auto_detected: false,
                locked: true,
              };
              const targetId = base.is_default ? undefined : base.id;
              const saved = await api.saveCalibration(payload, targetId);
              setCalId(saved.id);
              setCalibrations((prev) =>
                prev.some((c) => c.id === saved.id)
                  ? prev.map((c) => (c.id === saved.id ? saved : c))
                  : [...prev, saved]
              );
              visionRef.current?.updateCalibration(saved.id);
            }}
            ocrAlert={ocrAlert}
            onDismissAlert={() => setOcrAlert(null)}
            droppedMsg={droppedMsg}
            onDismissDropped={() => setDroppedMsg(null)}
          />
        )}
      </main>

      {captureError && (
        <div className="fixed bottom-4 right-4 z-40 rounded-md border border-amber-500/50 bg-stealth-panel px-3 py-2 text-xs text-amber-300" data-testid="capture-error-toast" role="alert">
          {captureError}
          <button className="ml-2 underline" onClick={() => setCaptureError(null)}>Dismiss</button>
        </div>
      )}

      {calOpen && calibrations.length > 0 && (
        <CalibrationOverlay
          calibrations={calibrations}
          initialId={calId}
          stream={captureStream}
          lastAck={lastAck}
          nickname={nickname}
          onNicknameDetected={(detected) => setNickname((cur) => cur || detected)}
          onStartCapture={(id) => {
            setCalId(id);
            void getVision().start(id);
          }}
          onStopCapture={() => visionRef.current?.stop('Screen capture stopped — Manual Mode active.')}
          onCalibrationChanged={(id) => {
            setCalId(id);
            visionRef.current?.updateCalibration(id);
          }}
          grabFrame={() => getVision().grabCurrentFrameBlob()}
          onSaved={(cal) => {
            setCalibrations((prev) =>
              prev.some((c) => c.id === cal.id) ? prev.map((c) => (c.id === cal.id ? cal : c)) : [cal, ...prev]
            );
            setCalId(cal.id);
            visionRef.current?.updateCalibration(cal.id);
          }}
          onClose={() => setCalOpen(false)}
        />
      )}

      {endingShoe && (
        <EndShoeDialog
          incognito={snapshot?.incognito ?? incognitoPref}
          onConfirm={handleEndShoe}
          onCancel={() => setEndingShoe(false)}
        />
      )}

      <ChatDrawer snapshot={snapshot} />
    </div>
  );
};

export default App;
