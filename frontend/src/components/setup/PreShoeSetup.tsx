import React from 'react';
import { Crosshair, DollarSign, Layers, Play, RotateCcw, ShieldCheck, Sliders } from 'lucide-react';
import { Badge, Button, Card, Input } from '../ui/primitives';
import {
  type BaselineValidationResult,
  getDefaultBetRamp,
  getDefaultWongThreshold,
} from '../../constants/betRamps';
import {
  VALID_RANKS,
  findSystemMeta,
  formatRunningCount,
  formatTagValue,
} from '../../constants/countingSystems';
import type {
  BaselineMathResponse,
  BetRampStep,
  CountingSystemId,
  CountingSystemMeta,
  RuleConfig,
  SideBetConfig,
  SideBetThresholdsResponse,
} from '../../types/blackjack';
import { BaselinePreviewCard } from './BaselinePreviewCard';
import { SideBetPaytableCard } from './SideBetPaytableCard';

interface PreShoeSetupProps {
  rules: RuleConfig;
  systems: CountingSystemMeta[];
  baseline: BaselineMathResponse | null;
  baselineLoading: boolean;
  baselineApiError: string | null;
  validation: BaselineValidationResult;
  starting: boolean;
  errorMsg: string | null;
  onChangeRules: (patch: Partial<RuleConfig>) => void;
  onSelectSystem: (system: CountingSystemId) => void;
  onSelectDecks: (decks: 4 | 6 | 8) => void;
  onResetDefaultRamp: () => void;
  sideBets: SideBetConfig;
  sideBetThresholds: SideBetThresholdsResponse | null;
  onChangeSideBets: (next: SideBetConfig) => void;
  onStartShoe: () => void;
  nickname?: string;
  onNicknameChange?: (v: string) => void;
  onOpenCalibration?: () => void;
}

const DECK_OPTIONS: Array<{ decks: 4 | 6 | 8; cards: number }> = [
  { decks: 4, cards: 208 },
  { decks: 6, cards: 312 },
  { decks: 8, cards: 416 },
];

const MAX_SPLIT_OPTIONS: Array<2 | 3 | 4> = [2, 3, 4];

function parseNumericInput(raw: string): number {
  if (raw.trim() === '') return Number.NaN;
  return Number(raw);
}

export const PreShoeSetup: React.FC<PreShoeSetupProps> = ({
  sideBets,
  sideBetThresholds,
  onChangeSideBets,
  rules,
  systems,
  baseline,
  baselineLoading,
  baselineApiError,
  validation,
  starting,
  errorMsg,
  onChangeRules,
  onSelectSystem,
  onSelectDecks,
  onResetDefaultRamp,
  onStartShoe,
  nickname = '',
  onNicknameChange = () => {},
  onOpenCalibration = () => {},
}) => {
  const { decks, counting_system: countingSystem } = rules;
  const sysMeta = findSystemMeta(systems, countingSystem);
  const isRcMode = sysMeta.count_mode === 'running_count';
  const countUnitLabel = isRcMode ? 'RC' : 'TC';
  const countFullLabel = isRcMode ? 'Running Count (RC)' : 'True Count (TC)';
  const startingCards = decks * 52;
  const irc = sysMeta.irc_by_decks[String(decks)] ?? 0;

  const { fieldErrors, invalidRampIndices } = validation;

  const updateRampStep = (idx: number, patch: Partial<BetRampStep>) => {
    const next = rules.bet_ramp.map((step, i) => (i === idx ? { ...step, ...patch } : step));
    onChangeRules({ bet_ramp: next });
  };

  const handleSwitchWongMode = (enabled: boolean) => {
    if (!enabled) {
      // Ensure base units >= 1 when switching to 1-Unit Minimum Floor
      const clampedRamp = rules.bet_ramp.map((s) => ({
        ...s,
        units: Number.isFinite(s.units) && s.units < 1 ? 1 : s.units,
      }));
      onChangeRules({ wong_out_enabled: false, bet_ramp: clampedRamp });
    } else {
      const thresh = Number.isFinite(rules.wong_out_threshold)
        ? rules.wong_out_threshold
        : getDefaultWongThreshold(countingSystem, decks);
      onChangeRules({ wong_out_enabled: true, wong_out_threshold: thresh });
    }
  };

  const rulesSummary = [
    `${decks}D`,
    Number.isFinite(rules.penetration_pct) ? `${rules.penetration_pct}% Pen` : null,
    rules.h17 ? 'H17' : 'S17',
    rules.bj_payout,
    rules.peek_rule === 'enhc' ? 'ENHC' : 'US Peek',
    rules.das ? 'DAS' : 'NDAS',
    rules.late_surrender ? 'LS' : null,
    rules.rsa ? 'RSA' : null,
    `Max ${rules.max_split_hands}H`,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <div className="mx-auto w-full max-w-6xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-base font-semibold text-stealth-text">
            Pre-Shoe Configuration &amp; Baseline Math
          </h1>
          <p className="text-xs text-stealth-muted">
            Configure rules, penetration, bankroll, and {countFullLabel} bet spread for instant
            EV/hr &amp; Risk of Ruin preview.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="neutral">{rulesSummary}</Badge>
          <Badge tone="info">{startingCards} Starting Cards</Badge>
          <Badge tone={!isRcMode ? 'positive' : 'warn'}>
            {!isRcMode ? 'True Count Mode' : 'Running Count Mode'}
          </Badge>
          <Badge tone="neutral">IRC: {formatRunningCount(irc)}</Badge>
        </div>
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="rounded-md border border-rose-700/60 bg-rose-950/70 px-3.5 py-2.5 text-xs font-mono text-rose-200"
        >
          {errorMsg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Left Column: Rules, Penetration, Counting System, Bankroll & Bet Spread */}
        <Card className="lg:col-span-7 p-5 space-y-5">
          {/* Deck Count & Penetration */}
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-stealth-muted">
              <Layers className="h-3.5 w-3.5" />
              Shoe Deck Count &amp; Penetration (50%&ndash;85%)
            </div>
            <div className="grid grid-cols-3 gap-2.5">
              {DECK_OPTIONS.map((opt) => {
                const selected = decks === opt.decks;
                return (
                  <button
                    key={opt.decks}
                    type="button"
                    data-testid={`deck-btn-${opt.decks}`}
                    onClick={() => onSelectDecks(opt.decks)}
                    className={`rounded-md border px-3 py-2.5 text-left transition-colors ${
                      selected
                        ? 'border-emerald-500/70 bg-emerald-950/50 text-emerald-100'
                        : 'border-stealth-border bg-stealth-bg hover:bg-stealth-elevated text-stealth-text'
                    }`}
                  >
                    <div className="text-sm font-semibold">{opt.decks} Decks</div>
                    <div className="text-xs font-mono text-stealth-muted">
                      {opt.cards} cards ({opt.decks.toFixed(2)}d)
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Penetration Slider + Exact % Input */}
            <div className="rounded-md border border-stealth-border bg-stealth-bg p-3 space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <label
                  htmlFor="penetration-slider"
                  className="text-xs font-mono text-stealth-text"
                >
                  Cut-Card Penetration:{' '}
                  <span className="font-bold text-emerald-300">
                    {Number.isFinite(rules.penetration_pct) ? `${rules.penetration_pct}%` : '—'}
                  </span>{' '}
                  {Number.isFinite(rules.penetration_pct) && (
                    <span className="text-stealth-muted">
                      (~{Math.round(startingCards * (rules.penetration_pct / 100))}/{startingCards}{' '}
                      cards dealt)
                    </span>
                  )}
                </label>

                <div className="flex items-center gap-1.5 w-24">
                  <Input
                    type="number"
                    min={50}
                    max={85}
                    step={1}
                    data-testid="penetration-input"
                    aria-label="Penetration percentage"
                    value={Number.isNaN(rules.penetration_pct) ? '' : rules.penetration_pct}
                    onChange={(e) =>
                      onChangeRules({ penetration_pct: parseNumericInput(e.target.value) })
                    }
                    className={`font-mono text-xs py-1 ${
                      fieldErrors.penetration_pct
                        ? 'border-rose-500/85 bg-rose-950/30 text-rose-100 focus:border-rose-500'
                        : ''
                    }`}
                  />
                  <span className="text-xs font-mono text-stealth-muted">%</span>
                </div>
              </div>

              <input
                id="penetration-slider"
                type="range"
                min={50}
                max={85}
                step={1}
                data-testid="penetration-slider"
                value={
                  Number.isFinite(rules.penetration_pct)
                    ? Math.max(50, Math.min(85, rules.penetration_pct))
                    : 75
                }
                onChange={(e) => onChangeRules({ penetration_pct: Number(e.target.value) })}
                className="w-full accent-emerald-500 cursor-pointer"
              />

              {fieldErrors.penetration_pct && (
                <div
                  data-testid="error-penetration"
                  className="text-[11px] font-mono text-rose-300"
                >
                  {fieldErrors.penetration_pct}
                </div>
              )}
            </div>
          </div>

          {/* Classic 7-Seat Table Rules */}
          <div className="space-y-3 pt-2 border-t border-stealth-border">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-stealth-muted">
              <ShieldCheck className="h-3.5 w-3.5" />
              Classic 7-Seat Table Rules
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5 space-y-1.5">
                <div className="text-[11px] font-mono text-stealth-muted">Dealer Soft 17</div>
                <div className="grid grid-cols-2 gap-1.5">
                  <Button
                    size="xs"
                    variant={!rules.h17 ? 'primary' : 'default'}
                    data-testid="rule-s17"
                    onClick={() => onChangeRules({ h17: false })}
                  >
                    S17
                  </Button>
                  <Button
                    size="xs"
                    variant={rules.h17 ? 'primary' : 'default'}
                    data-testid="rule-h17"
                    onClick={() => onChangeRules({ h17: true })}
                  >
                    H17
                  </Button>
                </div>
              </div>

              <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5 space-y-1.5">
                <div className="text-[11px] font-mono text-stealth-muted">Blackjack Payout</div>
                <div className="grid grid-cols-2 gap-1.5">
                  <Button
                    size="xs"
                    variant={rules.bj_payout === '3:2' ? 'primary' : 'default'}
                    data-testid="rule-payout-32"
                    onClick={() => onChangeRules({ bj_payout: '3:2' })}
                  >
                    3:2
                  </Button>
                  <Button
                    size="xs"
                    variant={rules.bj_payout === '6:5' ? 'amber' : 'default'}
                    data-testid="rule-payout-65"
                    onClick={() => onChangeRules({ bj_payout: '6:5' })}
                  >
                    6:5
                  </Button>
                </div>
              </div>

              <div className="rounded-md border border-stealth-border bg-stealth-bg p-2.5 space-y-1.5">
                <div className="text-[11px] font-mono text-stealth-muted">Dealer Hole Card</div>
                <div className="grid grid-cols-2 gap-1.5">
                  <Button
                    size="xs"
                    variant={rules.peek_rule === 'us_peek' ? 'primary' : 'default'}
                    data-testid="rule-us-peek"
                    onClick={() => onChangeRules({ peek_rule: 'us_peek' })}
                  >
                    US Peek
                  </Button>
                  <Button
                    size="xs"
                    variant={rules.peek_rule === 'enhc' ? 'amber' : 'default'}
                    data-testid="rule-enhc"
                    onClick={() => onChangeRules({ peek_rule: 'enhc' })}
                  >
                    ENHC
                  </Button>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              <button
                type="button"
                data-testid="rule-das"
                onClick={() => onChangeRules({ das: !rules.das })}
                className={`rounded-md border px-3 py-2 text-left transition-colors ${
                  rules.das
                    ? 'border-emerald-500/70 bg-emerald-950/40 text-emerald-100'
                    : 'border-stealth-border bg-stealth-bg text-stealth-muted hover:text-stealth-text'
                }`}
              >
                <div className="text-xs font-semibold">DAS</div>
                <div className="text-[10px] font-mono">
                  {rules.das ? 'Double After Split: ON' : 'No DAS'}
                </div>
              </button>

              <button
                type="button"
                data-testid="rule-ls"
                onClick={() => onChangeRules({ late_surrender: !rules.late_surrender })}
                className={`rounded-md border px-3 py-2 text-left transition-colors ${
                  rules.late_surrender
                    ? 'border-emerald-500/70 bg-emerald-950/40 text-emerald-100'
                    : 'border-stealth-border bg-stealth-bg text-stealth-muted hover:text-stealth-text'
                }`}
              >
                <div className="text-xs font-semibold">Late Surrender</div>
                <div className="text-[10px] font-mono">
                  {rules.late_surrender ? 'Enabled (Fab 4)' : 'Disabled'}
                </div>
              </button>

              <button
                type="button"
                data-testid="rule-rsa"
                onClick={() => onChangeRules({ rsa: !rules.rsa })}
                className={`rounded-md border px-3 py-2 text-left transition-colors ${
                  rules.rsa
                    ? 'border-emerald-500/70 bg-emerald-950/40 text-emerald-100'
                    : 'border-stealth-border bg-stealth-bg text-stealth-muted hover:text-stealth-text'
                }`}
              >
                <div className="text-xs font-semibold">Resplit Aces</div>
                <div className="text-[10px] font-mono">
                  {rules.rsa ? 'RSA Allowed' : '1-Card Freeze'}
                </div>
              </button>

              <div className="rounded-md border border-stealth-border bg-stealth-bg px-2.5 py-2 space-y-1">
                <div className="text-[11px] font-mono text-stealth-muted">Max Split Hands</div>
                <div className="grid grid-cols-3 gap-1">
                  {MAX_SPLIT_OPTIONS.map((mh) => (
                    <Button
                      key={mh}
                      size="xs"
                      variant={rules.max_split_hands === mh ? 'primary' : 'default'}
                      data-testid={`rule-max-splits-${mh}`}
                      onClick={() => onChangeRules({ max_split_hands: mh })}
                    >
                      {mh}
                    </Button>
                  ))}
                </div>
              </div>
            </div>
          </div>

          {/* Counting System Selector */}
          <div className="space-y-2.5 pt-2 border-t border-stealth-border">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-stealth-muted">
              <Sliders className="h-3.5 w-3.5" />
              Counting System
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {systems.map((sys) => {
                const selected = sys.id === countingSystem;
                const sysIrc = sys.irc_by_decks[String(decks)] ?? 0;
                return (
                  <button
                    key={sys.id}
                    type="button"
                    data-testid={`system-btn-${sys.id}`}
                    onClick={() => onSelectSystem(sys.id)}
                    className={`rounded-md border px-3.5 py-2.5 text-left transition-colors ${
                      selected
                        ? 'border-emerald-500/70 bg-emerald-950/50 text-emerald-100'
                        : 'border-stealth-border bg-stealth-bg hover:bg-stealth-elevated text-stealth-text'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold">{sys.name}</span>
                      <span className="text-[11px] font-mono text-stealth-muted">
                        {sys.balanced ? 'Balanced' : 'Unbalanced'}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center justify-between text-[11px] font-mono text-stealth-muted">
                      <span>
                        Mode: {sys.count_mode === 'true_count' ? 'True Count' : 'Running Count'}
                      </span>
                      <span>IRC ({decks}D): {formatRunningCount(sysIrc)}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Bankroll, Unit Size, Pace & Negative-Count Guardrail */}
          <div className="space-y-3 pt-2 border-t border-stealth-border">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-stealth-muted">
                <DollarSign className="h-3.5 w-3.5" />
                Bankroll &amp; Bet Spread ({countFullLabel})
              </div>
              <Button
                size="xs"
                variant="ghost"
                onClick={onResetDefaultRamp}
                title={`Reset bet ramp to default ${sysMeta.name} (${decks}D) values`}
              >
                <RotateCcw className="h-3 w-3" />
                Reset Ramp
              </Button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs font-mono">
              <div className="space-y-1">
                <label htmlFor="bankroll-input" className="text-stealth-muted">
                  Bankroll ($)
                </label>
                <Input
                  id="bankroll-input"
                  type="number"
                  step={100}
                  data-testid="bankroll-input"
                  value={Number.isNaN(rules.bankroll) ? '' : rules.bankroll}
                  onChange={(e) =>
                    onChangeRules({ bankroll: parseNumericInput(e.target.value) })
                  }
                  className={`font-mono ${
                    fieldErrors.bankroll
                      ? 'border-rose-500/85 bg-rose-950/30 text-rose-100 focus:border-rose-500'
                      : ''
                  }`}
                />
                {fieldErrors.bankroll && (
                  <div data-testid="error-bankroll" className="text-[11px] text-rose-300">
                    {fieldErrors.bankroll}
                  </div>
                )}
              </div>

              <div className="space-y-1">
                <label htmlFor="unit-size-input" className="text-stealth-muted">
                  1-Unit Size ($)
                </label>
                <Input
                  id="unit-size-input"
                  type="number"
                  step={5}
                  data-testid="unit-size-input"
                  value={Number.isNaN(rules.unit_size) ? '' : rules.unit_size}
                  onChange={(e) =>
                    onChangeRules({ unit_size: parseNumericInput(e.target.value) })
                  }
                  className={`font-mono ${
                    fieldErrors.unit_size
                      ? 'border-rose-500/85 bg-rose-950/30 text-rose-100 focus:border-rose-500'
                      : ''
                  }`}
                />
                {fieldErrors.unit_size && (
                  <div data-testid="error-unit-size" className="text-[11px] text-rose-300">
                    {fieldErrors.unit_size}
                  </div>
                )}
              </div>

              <div className="space-y-1">
                <label htmlFor="hands-per-hour-input" className="text-stealth-muted">
                  Hands / Hour
                </label>
                <Input
                  id="hands-per-hour-input"
                  type="number"
                  min={10}
                  max={500}
                  step={10}
                  data-testid="hands-per-hour-input"
                  value={Number.isNaN(rules.hands_per_hour) ? '' : rules.hands_per_hour}
                  onChange={(e) =>
                    onChangeRules({ hands_per_hour: parseNumericInput(e.target.value) })
                  }
                  className={`font-mono ${
                    fieldErrors.hands_per_hour
                      ? 'border-rose-500/85 bg-rose-950/30 text-rose-100 focus:border-rose-500'
                      : ''
                  }`}
                />
                {fieldErrors.hands_per_hour && (
                  <div data-testid="error-hands-per-hour" className="text-[11px] text-rose-300">
                    {fieldErrors.hands_per_hour}
                  </div>
                )}
              </div>
            </div>

            {/* Negative-Count Guardrail: Wong Out vs. 1-Unit Minimum Floor */}
            <div className="rounded-md border border-stealth-border bg-stealth-bg p-3 space-y-2">
              <div className="text-[11px] font-mono text-stealth-muted">
                Negative-Count Behavior (Guardrail #6)
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="xs"
                  variant={rules.wong_out_enabled ? 'primary' : 'default'}
                  data-testid="mode-wong-out"
                  onClick={() => handleSwitchWongMode(true)}
                >
                  Wong Out / Sit Out
                </Button>
                <Button
                  size="xs"
                  variant={!rules.wong_out_enabled ? 'primary' : 'default'}
                  data-testid="mode-min-floor"
                  onClick={() => handleSwitchWongMode(false)}
                >
                  Play All / 1-Unit Minimum Floor
                </Button>

                {rules.wong_out_enabled && (
                  <div className="flex items-center gap-1.5 ml-auto text-xs font-mono">
                    <span className="text-stealth-muted">Sit Out at {countUnitLabel} &le;</span>
                    <Input
                      type="number"
                      step={0.5}
                      data-testid="wong-threshold-input"
                      value={
                        Number.isNaN(rules.wong_out_threshold) ? '' : rules.wong_out_threshold
                      }
                      onChange={(e) =>
                        onChangeRules({
                          wong_out_threshold: parseNumericInput(e.target.value),
                        })
                      }
                      className={`w-20 py-1 text-xs font-mono ${
                        fieldErrors.wong_out_threshold
                          ? 'border-rose-500/85 bg-rose-950/30 text-rose-100'
                          : ''
                      }`}
                    />
                  </div>
                )}
              </div>
              {!rules.wong_out_enabled && (
                <div className="text-[11px] font-mono text-stealth-muted">
                  Locks recommended wager strictly at &ge; 1 unit (never 0) during negative counts.
                </div>
              )}
            </div>

            {/* Dynamic TC / RC Bet Ramp Editor */}
            <div className="space-y-2" data-testid="bet-ramp-editor">
              <div className="flex items-center justify-between text-[11px] font-mono text-stealth-muted">
                <span data-testid="bet-ramp-mode-label">
                  Bet Spread Units by {isRcMode ? 'Running Count (RC)' : 'True Count (TC)'}
                </span>
                <span>1u = ${Number.isFinite(rules.unit_size) ? rules.unit_size : 0}</span>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2 font-mono text-xs">
                {rules.bet_ramp.map((step, idx) => {
                  const isInvalid = invalidRampIndices.includes(idx);
                  const nextMin = rules.bet_ramp[idx + 1]?.min_count;
                  const baseLabel =
                    idx === 0
                      ? Number.isFinite(nextMin)
                        ? `${countUnitLabel} < ${nextMin > 0 ? `+${nextMin}` : nextMin}`
                        : `${countUnitLabel} Base`
                      : null;

                  return (
                    <div
                      key={idx}
                      data-testid={`ramp-step-${idx}`}
                      className={`rounded-md border p-2 space-y-1.5 ${
                        isInvalid
                          ? 'border-rose-500/85 bg-rose-950/30'
                          : 'border-stealth-border bg-stealth-bg'
                      }`}
                    >
                      {idx === 0 ? (
                        <div className="text-[11px] text-stealth-muted truncate" title={baseLabel ?? ''}>
                          {baseLabel}
                        </div>
                      ) : (
                        <div className="flex items-center gap-1">
                          <span className="text-[10px] text-stealth-muted shrink-0">
                            {countUnitLabel}&ge;
                          </span>
                          <input
                            type="number"
                            step={1}
                            data-testid={`ramp-min-${idx}`}
                            aria-label={`Ramp step ${idx + 1} minimum ${countUnitLabel}`}
                            value={Number.isNaN(step.min_count) ? '' : step.min_count}
                            onChange={(e) =>
                              updateRampStep(idx, {
                                min_count: parseNumericInput(e.target.value),
                              })
                            }
                            className="w-full rounded border border-stealth-border bg-stealth-panel px-1.5 py-0.5 text-xs text-stealth-text focus:outline-none focus:border-emerald-500/70"
                          />
                        </div>
                      )}

                      <div className="flex items-center gap-1">
                        <input
                          type="number"
                          min={rules.wong_out_enabled ? 0 : 1}
                          max={500}
                          step={1}
                          data-testid={`ramp-units-${idx}`}
                          aria-label={`Ramp step ${idx + 1} units`}
                          value={Number.isNaN(step.units) ? '' : step.units}
                          onChange={(e) =>
                            updateRampStep(idx, { units: parseNumericInput(e.target.value) })
                          }
                          className={`w-full rounded border px-1.5 py-1 text-xs font-bold focus:outline-none ${
                            isInvalid
                              ? 'border-rose-500/85 bg-rose-950/40 text-rose-100'
                              : 'border-stealth-border bg-stealth-panel text-emerald-300 focus:border-emerald-500/70'
                          }`}
                        />
                        <span className="text-[10px] text-stealth-muted">u</span>
                      </div>
                    </div>
                  );
                })}
              </div>

              {fieldErrors.bet_ramp && (
                <div data-testid="error-bet-ramp" className="text-[11px] font-mono text-rose-300">
                  {fieldErrors.bet_ramp}
                </div>
              )}
            </div>
          </div>
        </Card>

        {/* Right Column: Instant Baseline Preview + Card Tag Reference + Start Live Shoe */}
        <div className="lg:col-span-5 space-y-4">
          <BaselinePreviewCard
            baseline={baseline}
            handsPerHour={rules.hands_per_hour}
            loading={baselineLoading}
            hasValidationError={validation.hasErrors}
            apiError={baselineApiError}
          />

          <SideBetPaytableCard
            config={sideBets}
            thresholds={sideBetThresholds}
            onChange={onChangeSideBets}
          />

          <Card className="p-5 space-y-4">
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-stealth-muted">
                  Card Tag Values ({sysMeta.name})
                </span>
                <span className="text-[11px] font-mono text-stealth-muted">
                  {sysMeta.requires_red_7_color ? 'Split Red/Black 7' : 'Single 7 Button'}
                </span>
              </div>

              <div className="grid grid-cols-5 sm:grid-cols-7 gap-1.5 font-mono text-xs">
                {VALID_RANKS.map((rank) => {
                  if (rank === '7' && sysMeta.requires_red_7_color) {
                    return (
                      <React.Fragment key="red-black-7">
                        <div className="rounded border border-rose-700/50 bg-rose-950/40 px-1.5 py-1.5 text-center">
                          <div className="font-semibold text-rose-200">R7</div>
                          <div className="text-[11px] text-emerald-300">
                            {formatTagValue(sysMeta.red_7_tag)}
                          </div>
                        </div>
                        <div className="rounded border border-stealth-border bg-stealth-bg px-1.5 py-1.5 text-center">
                          <div className="font-semibold text-stealth-text">B7</div>
                          <div className="text-[11px] text-stealth-muted">
                            {formatTagValue(sysMeta.black_7_tag)}
                          </div>
                        </div>
                      </React.Fragment>
                    );
                  }
                  const tag = sysMeta.tags[rank] ?? 0;
                  const tagColor =
                    tag > 0
                      ? 'text-emerald-300'
                      : tag < 0
                        ? 'text-rose-300'
                        : 'text-stealth-muted';
                  return (
                    <div
                      key={rank}
                      className="rounded border border-stealth-border bg-stealth-bg px-1.5 py-1.5 text-center"
                    >
                      <div className="font-semibold text-stealth-text">{rank}</div>
                      <div className={`text-[11px] ${tagColor}`}>{formatTagValue(tag)}</div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="pt-3 border-t border-stealth-border space-y-2" data-testid="ocr-setup-block">
              <label className="text-xs text-stealth-muted block">Player nickname (as shown at the table)</label>
              <Input
                value={nickname}
                placeholder="Your table nickname"
                onChange={(e) => onNicknameChange(e.target.value)}
                data-testid="player-nickname-input"
              />
              <Button variant="outline" size="sm" className="w-full" onClick={onOpenCalibration} data-testid="calibrate-rois-btn">
                <Crosshair className="h-4 w-4" /> Calibrate Screen ROIs...
              </Button>
            </div>

            <div className="pt-3 border-t border-stealth-border">
              <Button
                variant="primary"
                size="lg"
                className="w-full"
                disabled={starting || validation.hasErrors}
                onClick={onStartShoe}
                data-testid="start-live-shoe-btn"
              >
                <Play className="h-4 w-4" />
                {starting ? 'Starting Live Shoe...' : 'Start Live Shoe'}
              </Button>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
};
