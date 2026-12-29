import React from 'react';
import { Badge, Button, Card, Input } from '../ui/primitives';
import {
  getStudioDefaults,
  isValidMultiplier,
} from '../../constants/sideBets';
import type { SideBetConfig, SideBetThresholdsResponse, StudioType } from '../../types/blackjack';

interface SideBetPaytableCardProps {
  config: SideBetConfig;
  thresholds: SideBetThresholdsResponse | null;
  onChange: (next: SideBetConfig) => void;
}

const PP_FIELDS: Array<{ key: 'perfect' | 'colored' | 'mixed'; label: string }> = [
  { key: 'perfect', label: 'Perfect Pair' },
  { key: 'colored', label: 'Colored Pair' },
  { key: 'mixed', label: 'Mixed Pair' },
];

const T3_FIELDS: Array<{
  key: 'suited_trips' | 'straight_flush' | 'three_of_a_kind' | 'straight' | 'flush';
  label: string;
}> = [
  { key: 'suited_trips', label: 'Suited Trips' },
  { key: 'straight_flush', label: 'Straight Flush' },
  { key: 'three_of_a_kind', label: 'Three of a Kind' },
  { key: 'straight', label: 'Straight' },
  { key: 'flush', label: 'Flush' },
];

const STUDIOS: Array<{ id: StudioType; label: string }> = [
  { id: 'evolution', label: 'Evolution' },
  { id: 'pragmatic', label: 'Pragmatic Play' },
];

function parse(raw: string): number {
  return raw.trim() === '' ? Number.NaN : Number(raw);
}

export const SideBetPaytableCard: React.FC<SideBetPaytableCardProps> = ({
  config,
  thresholds,
  onChange,
}) => {
  const setPP = (key: string, value: number) =>
    onChange({ ...config, studio: 'custom', perfect_pairs: { ...config.perfect_pairs, [key]: value } });
  const setT3 = (key: string, value: number) =>
    onChange({
      ...config,
      studio: 'custom',
      twenty_one_plus_three: { ...config.twenty_one_plus_three, [key]: value },
    });

  const renderField = (
    testId: string,
    label: string,
    value: number,
    onVal: (v: number) => void
  ) => {
    const invalid = !isValidMultiplier(value);
    return (
      <label key={testId} className="flex items-center justify-between gap-2 text-xs font-mono">
        <span className="text-stealth-muted">{label}</span>
        <span className="flex items-center gap-1">
          <Input
            type="number"
            min={0}
            data-testid={testId}
            className={`w-20 text-right ${invalid ? 'border-rose-500' : ''}`}
            value={Number.isNaN(value) ? '' : value}
            onChange={(e) => onVal(parse(e.target.value))}
          />
          <span className="text-stealth-muted">:1</span>
        </span>
      </label>
    );
  };

  return (
    <Card className="p-5 space-y-4" data-testid="side-bet-paytable-card">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-stealth-muted">
          Side-Bet Paytables
        </span>
        <div className="flex gap-1.5">
          {STUDIOS.map((s) => (
            <Button
              key={s.id}
              type="button"
              data-testid={`side-bet-studio-${s.id}`}
              variant={config.studio === s.id ? 'primary' : 'default'}
              onClick={() => onChange(getStudioDefaults(s.id))}
            >
              {s.label}
            </Button>
          ))}
          {config.studio === 'custom' && <Badge tone="info">Custom</Badge>}
        </div>
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between text-xs">
          <span className="font-semibold text-stealth-text">Perfect Pairs</span>
          {thresholds && (
            <span className="font-mono text-stealth-muted" data-testid="pp-base-ev">
              Base EV {thresholds.perfect_pairs.base_ev_pct.toFixed(2)}%
            </span>
          )}
        </div>
        {PP_FIELDS.map((f) =>
          renderField(`pp-${f.key}`, f.label, config.perfect_pairs[f.key], (v) => setPP(f.key, v))
        )}
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between text-xs">
          <span className="font-semibold text-stealth-text">21+3</span>
          {thresholds && (
            <span className="font-mono text-stealth-muted" data-testid="t3-base-ev">
              Base EV {thresholds.twenty_one_plus_three.base_ev_pct.toFixed(2)}%
            </span>
          )}
        </div>
        {T3_FIELDS.map((f) =>
          renderField(`t3-${f.key}`, f.label, config.twenty_one_plus_three[f.key], (v) =>
            setT3(f.key, v)
          )
        )}
      </div>

      <label className="flex items-center justify-between text-xs font-mono">
        <span className="text-stealth-muted">
          Insurance (2:1){thresholds ? ` · base ${thresholds.insurance.base_ev_pct.toFixed(2)}%` : ''}
        </span>
        <input
          type="checkbox"
          data-testid="insurance-enabled"
          checked={config.insurance_enabled}
          onChange={(e) => onChange({ ...config, insurance_enabled: e.target.checked })}
        />
      </label>
    </Card>
  );
};
