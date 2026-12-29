import type { CountingSystemId, CountingSystemMeta } from '../types/blackjack';

export const VALID_RANKS = [
  '2',
  '3',
  '4',
  '5',
  '6',
  '7',
  '8',
  '9',
  '10',
  'J',
  'Q',
  'K',
  'A',
] as const;

export const ALL_SEAT_IDS = [
  'seat_1',
  'seat_2',
  'seat_3',
  'seat_4',
  'seat_5',
  'seat_6',
  'seat_7',
] as const;

export const DEFAULT_COUNTING_SYSTEMS: CountingSystemMeta[] = [
  {
    id: 'hi_lo',
    name: 'Hi-Lo',
    balanced: true,
    count_mode: 'true_count',
    requires_red_7_color: false,
    tags: {
      '2': 1, '3': 1, '4': 1, '5': 1, '6': 1,
      '7': 0, '8': 0, '9': 0,
      '10': -1, J: -1, Q: -1, K: -1, A: -1,
    },
    red_7_tag: 0,
    black_7_tag: 0,
    irc_by_decks: { '4': 0, '6': 0, '8': 0 },
  },
  {
    id: 'wong_halves',
    name: 'Wong Halves',
    balanced: true,
    count_mode: 'true_count',
    requires_red_7_color: false,
    tags: {
      '2': 0.5, '3': 1, '4': 1, '5': 1.5, '6': 1,
      '7': 0.5, '8': 0, '9': -0.5,
      '10': -1, J: -1, Q: -1, K: -1, A: -1,
    },
    red_7_tag: 0.5,
    black_7_tag: 0.5,
    irc_by_decks: { '4': 0, '6': 0, '8': 0 },
  },
  {
    id: 'zen',
    name: 'Zen Count',
    balanced: true,
    count_mode: 'true_count',
    requires_red_7_color: false,
    tags: {
      '2': 1, '3': 1, '4': 2, '5': 2, '6': 2,
      '7': 1, '8': 0, '9': 0,
      '10': -2, J: -2, Q: -2, K: -2, A: -1,
    },
    red_7_tag: 1,
    black_7_tag: 1,
    irc_by_decks: { '4': 0, '6': 0, '8': 0 },
  },
  {
    id: 'ko',
    name: 'Knock-Out (KO)',
    balanced: false,
    count_mode: 'running_count',
    requires_red_7_color: false,
    tags: {
      '2': 1, '3': 1, '4': 1, '5': 1, '6': 1,
      '7': 1, '8': 0, '9': 0,
      '10': -1, J: -1, Q: -1, K: -1, A: -1,
    },
    red_7_tag: 1,
    black_7_tag: 1,
    irc_by_decks: { '4': -12, '6': -20, '8': -28 },
  },
  {
    id: 'tko',
    name: 'True-Counted KO (TKO)',
    balanced: false,
    count_mode: 'true_count',
    requires_red_7_color: false,
    tags: {
      '2': 1, '3': 1, '4': 1, '5': 1, '6': 1,
      '7': 1, '8': 0, '9': 0,
      '10': -1, J: -1, Q: -1, K: -1, A: -1,
    },
    red_7_tag: 1,
    black_7_tag: 1,
    irc_by_decks: { '4': -16, '6': -24, '8': -32 },
  },
  {
    id: 'red_7',
    name: 'Red 7',
    balanced: false,
    count_mode: 'running_count',
    requires_red_7_color: true,
    tags: {
      '2': 1, '3': 1, '4': 1, '5': 1, '6': 1,
      '7': 0.5, '8': 0, '9': 0,
      '10': -1, J: -1, Q: -1, K: -1, A: -1,
    },
    red_7_tag: 1,
    black_7_tag: 0,
    irc_by_decks: { '4': -8, '6': -12, '8': -16 },
  },
];

export function findSystemMeta(
  systems: CountingSystemMeta[],
  id: CountingSystemId
): CountingSystemMeta {
  return (
    systems.find((s) => s.id === id) ??
    DEFAULT_COUNTING_SYSTEMS.find((s) => s.id === id) ??
    DEFAULT_COUNTING_SYSTEMS[0]
  );
}

export function formatTagValue(val: number): string {
  if (val === 0) return '0';
  return val > 0 ? `+${val}` : `${val}`;
}

export function formatRunningCount(rc: number): string {
  if (Object.is(rc, -0) || rc === 0) return '0';
  const str = Number.isInteger(rc) ? `${rc}` : `${Number(rc.toFixed(2))}`;
  return rc > 0 ? `+${str}` : str;
}

export function formatTrueCount(tc: number): string {
  if (Object.is(tc, -0) || tc === 0) return '0.0';
  const rounded2 = Math.round(tc * 100) / 100;
  const isOneDec = Math.abs(rounded2 * 10 - Math.round(rounded2 * 10)) < 1e-6;
  const formatted = isOneDec ? rounded2.toFixed(1) : rounded2.toFixed(2);
  return rounded2 > 0 ? `+${formatted}` : formatted;
}

export function formatSeatLabel(seatId: string): string {
  if (seatId === 'dealer') return 'Dealer';
  const num = seatId.replace('seat_', '');
  return `Seat ${num}`;
}
