import type {
  PerfectPairsPaytable,
  SideBetConfig,
  StudioType,
  TwentyOnePlusThreePaytable,
} from '../types/blackjack';

export const DEFAULT_PERFECT_PAIRS: PerfectPairsPaytable = { perfect: 25, colored: 12, mixed: 6 };

export const DEFAULT_21_PLUS_3: TwentyOnePlusThreePaytable = {
  suited_trips: 100,
  straight_flush: 40,
  three_of_a_kind: 30,
  straight: 10,
  flush: 5,
};

export function getStudioDefaults(studio: StudioType): SideBetConfig {
  return {
    studio,
    perfect_pairs: { ...DEFAULT_PERFECT_PAIRS },
    twenty_one_plus_three: { ...DEFAULT_21_PLUS_3 },
    insurance_enabled: true,
  };
}

export const DEFAULT_SIDE_BET_CONFIG: SideBetConfig = getStudioDefaults('evolution');

export function isValidMultiplier(v: number): boolean {
  return Number.isFinite(v) && v >= 0 && v <= 1000;
}

export function sideBetConfigHasErrors(cfg: SideBetConfig): boolean {
  return (
    !Object.values(cfg.perfect_pairs).every(isValidMultiplier) ||
    !Object.values(cfg.twenty_one_plus_three).every(isValidMultiplier)
  );
}
