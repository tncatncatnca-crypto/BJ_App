import type {
  BetRampStep,
  CountMode,
  CountingSystemId,
  RuleConfig,
} from '../types/blackjack';

export function getSystemCountMode(systemId: CountingSystemId): CountMode {
  return systemId === 'ko' || systemId === 'red_7' ? 'running_count' : 'true_count';
}

export function getDefaultBetRamp(
  systemId: CountingSystemId,
  decks: 4 | 6 | 8
): BetRampStep[] {
  if (systemId === 'ko') {
    if (decks === 4) {
      return [
        { min_count: -99, units: 1 },
        { min_count: -1, units: 2 },
        { min_count: 1, units: 4 },
        { min_count: 2, units: 6 },
        { min_count: 3, units: 8 },
        { min_count: 4, units: 12 },
      ];
    }
    if (decks === 6) {
      return [
        { min_count: -99, units: 1 },
        { min_count: -4, units: 2 },
        { min_count: -2, units: 4 },
        { min_count: 0, units: 6 },
        { min_count: 2, units: 8 },
        { min_count: 4, units: 12 },
      ];
    }
    return [
      { min_count: -99, units: 1 },
      { min_count: -6, units: 2 },
      { min_count: -4, units: 4 },
      { min_count: -1, units: 6 },
      { min_count: 2, units: 8 },
      { min_count: 4, units: 12 },
    ];
  }

  if (systemId === 'red_7') {
    if (decks === 4) {
      return [
        { min_count: -99, units: 1 },
        { min_count: -1, units: 2 },
        { min_count: 0, units: 4 },
        { min_count: 1, units: 6 },
        { min_count: 2, units: 8 },
        { min_count: 3, units: 12 },
      ];
    }
    if (decks === 6) {
      return [
        { min_count: -99, units: 1 },
        { min_count: -2, units: 2 },
        { min_count: -1, units: 4 },
        { min_count: 0, units: 6 },
        { min_count: 1, units: 8 },
        { min_count: 2, units: 12 },
      ];
    }
    return [
      { min_count: -99, units: 1 },
      { min_count: -4, units: 2 },
      { min_count: -2, units: 4 },
      { min_count: 0, units: 6 },
      { min_count: 1, units: 8 },
      { min_count: 2, units: 12 },
    ];
  }

  // Balanced True Count systems (Hi-Lo, Wong Halves, Zen) & 0-neutral aligned TKO
  return [
    { min_count: -99, units: 1 },
    { min_count: 1, units: 2 },
    { min_count: 2, units: 4 },
    { min_count: 3, units: 6 },
    { min_count: 4, units: 8 },
    { min_count: 5, units: 12 },
  ];
}

export function getDefaultWongThreshold(
  systemId: CountingSystemId,
  decks: 4 | 6 | 8
): number {
  if (systemId === 'ko') {
    return decks === 4 ? -10 : decks === 6 ? -18 : -26;
  }
  if (systemId === 'red_7') {
    return decks === 4 ? -8 : decks === 6 ? -12 : -16;
  }
  return -2;
}

export interface BaselineValidationResult {
  hasErrors: boolean;
  fieldErrors: Partial<
    Record<
      'penetration_pct' | 'bankroll' | 'unit_size' | 'hands_per_hour' | 'wong_out_threshold' | 'bet_ramp',
      string
    >
  >;
  invalidRampIndices: number[];
}

export function validateBaselineInputs(rules: RuleConfig): BaselineValidationResult {
  const fieldErrors: BaselineValidationResult['fieldErrors'] = {};
  const invalidRampIndices = new Set<number>();

  if (!Number.isFinite(rules.penetration_pct) || rules.penetration_pct < 50 || rules.penetration_pct > 85) {
    fieldErrors.penetration_pct = 'Penetration must be between 50% and 85%.';
  }
  if (!Number.isFinite(rules.bankroll) || rules.bankroll <= 0) {
    fieldErrors.bankroll = 'Bankroll must be greater than $0.';
  }
  if (!Number.isFinite(rules.unit_size) || rules.unit_size <= 0) {
    fieldErrors.unit_size = 'Unit size must be greater than $0.';
  }
  if (
    !Number.isFinite(rules.hands_per_hour) ||
    rules.hands_per_hour < 10 ||
    rules.hands_per_hour > 500
  ) {
    fieldErrors.hands_per_hour = 'Hands/hr must be between 10 and 500.';
  }
  if (!Number.isFinite(rules.wong_out_threshold)) {
    fieldErrors.wong_out_threshold = 'Enter a valid numeric threshold.';
  }

  if (!Array.isArray(rules.bet_ramp) || rules.bet_ramp.length === 0) {
    fieldErrors.bet_ramp = 'Bet ramp must have at least one step.';
  } else {
    rules.bet_ramp.forEach((step, idx) => {
      if (!Number.isFinite(step.min_count) || !Number.isFinite(step.units)) {
        invalidRampIndices.add(idx);
        fieldErrors.bet_ramp = 'All bet ramp steps must be valid numbers.';
        return;
      }
      if (step.units < 0 || step.units > 500) {
        invalidRampIndices.add(idx);
        fieldErrors.bet_ramp = 'Bet units must be between 0 and 500.';
        return;
      }
      if (!rules.wong_out_enabled && step.units < 1) {
        invalidRampIndices.add(idx);
        fieldErrors.bet_ramp = '1-Unit Minimum Floor requires at least 1 unit per step.';
        return;
      }
      if (idx > 0) {
        const prev = rules.bet_ramp[idx - 1];
        if (Number.isFinite(prev.min_count) && step.min_count <= prev.min_count) {
          invalidRampIndices.add(idx);
          fieldErrors.bet_ramp = 'Count thresholds must strictly increase from left to right.';
        } else if (Number.isFinite(prev.units) && step.units < prev.units) {
          invalidRampIndices.add(idx);
          fieldErrors.bet_ramp =
            'Non-monotonic bet ramp: higher counts cannot wager fewer units.';
        }
      }
    });
  }

  return {
    hasErrors: Object.keys(fieldErrors).length > 0,
    fieldErrors,
    invalidRampIndices: Array.from(invalidRampIndices),
  };
}

export function formatSignedDollars(val: number): string {
  if (!Number.isFinite(val)) return '$0.00';
  const abs = Math.abs(val).toFixed(2);
  if (val > 0) return `+$${abs}`;
  if (val < 0) return `-$${abs}`;
  return `$${abs}`;
}

export function formatSignedPct(val: number): string {
  if (!Number.isFinite(val)) return '0.00%';
  const abs = Math.abs(val).toFixed(2);
  if (val > 0) return `+${abs}%`;
  if (val < 0) return `-${abs}%`;
  return `${abs}%`;
}
