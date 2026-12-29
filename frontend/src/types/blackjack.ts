export type CountingSystemId = 'hi_lo' | 'wong_halves' | 'zen' | 'ko' | 'tko' | 'red_7';
export type CountMode = 'true_count' | 'running_count';
export type BjPayout = '3:2' | '6:5';
export type PeekRule = 'us_peek' | 'enhc';
export type StudioType = 'evolution' | 'pragmatic' | 'custom';

export interface RuleConfig {
  decks: 4 | 6 | 8;
  penetration_pct: number;
  h17: boolean;
  das: boolean;
  late_surrender: boolean;
  bj_payout: BjPayout;
  peek_rule: PeekRule;
  rsa: boolean;
  max_split_hands: 2 | 3 | 4;
  counting_system: CountingSystemId;
  bankroll: number;
  unit_size: number;
  hands_per_hour: number;
  wong_out_enabled: boolean;
  wong_out_threshold: number;
  bet_ramp: BetRampStep[];
}

export type BaselineMathRequestPayload = RuleConfig;

export interface BetRampStep {
  min_count: number;
  units: number;
}

export interface BetSpreadProfile {
  id: string;
  name: string;
  count_mode: CountMode;
  ramp: BetRampStep[];
  created_at?: string;
  updated_at?: string;
}

export interface PerfectPairsPaytable {
  perfect: number;
  colored: number;
  mixed: number;
}

export interface TwentyOnePlusThreePaytable {
  suited_trips: number;
  straight_flush: number;
  three_of_a_kind: number;
  straight: number;
  flush: number;
}

export interface SideBetPaytable {
  id: string;
  name: string;
  studio_preset: StudioType;
  perfect_pairs: PerfectPairsPaytable;
  twenty_one_plus_three: TwentyOnePlusThreePaytable;
  insurance_enabled: boolean;
  is_default: boolean;
  updated_at?: string;
}

export interface RulePreset extends Omit<RuleConfig, 'bet_ramp'> {
  id: string;
  name: string;
  player_nickname: string;
  bet_spread_id: string | null;
  side_bet_paytable_id: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface RoiBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface SeatRoiItem {
  seat_index: number;
  seat_id: string;
  cards_roi: RoiBox;
  nickname_roi: RoiBox;
}

export interface RoiCalibration {
  id: string;
  name: string;
  studio: StudioType;
  ref_width: number;
  ref_height: number;
  dealer_roi: RoiBox;
  dealer_digital_roi?: RoiBox | null;
  viewport?: RoiBox | null;
  seats_roi: SeatRoiItem[];
  is_default: boolean;
  auto_detected?: boolean;
  locked?: boolean;
  detection_confidence?: number | null;
  updated_at?: string;
}

export interface AutoDetectResponse {
  studio: StudioType;
  ref_width: number;
  ref_height: number;
  viewport: RoiBox;
  dealer_roi: RoiBox;
  dealer_digital_roi: RoiBox | null;
  seats_roi: SeatRoiItem[];
  auto_detected: boolean;
  locked: boolean;
  detection_confidence: number;
  anchors: string[];
  nickname_seat_map: Record<string, string>;
  occupied_seats: string[];
  matched_my_seats: string[];
  detected_nickname: string;
}

export interface CountingSystemMeta {
  id: CountingSystemId;
  name: string;
  balanced: boolean;
  count_mode: CountMode;
  requires_red_7_color: boolean;
  tags: Record<string, number>;
  red_7_tag: number;
  black_7_tag: number;
  irc_by_decks: Record<string, number>;
}

export interface BaselineMathResponse {
  base_house_edge_pct: number;
  ev_per_hour: number;
  ev_per_100_hands: number;
  ror_pct: number;
  avg_bet: number;
  hourly_sd: number;
  play_rate_pct: number;
  count_mode: CountMode;
  compute_ms: number;
  tc_distribution: Array<{ count: number; freq_pct: number; edge_pct: number }>;
}

export interface SideBetThresholdsResponse {
  insurance: { base_ev_pct: number; positive_ev_threshold: string };
  perfect_pairs: { base_ev_pct: number; positive_ev_threshold: string };
  twenty_one_plus_three: { base_ev_pct: number; positive_ev_threshold: string };
}

export type CardSuit = 'S' | 'H' | 'D' | 'C';

export interface CardItem {
  id: string;
  rank: string;
  color: 'red' | 'black' | null;
  suit?: CardSuit | null;
}

export interface VisionDebugZone {
  id: string;
  box: RoiBox;
  state: 'idle' | 'committed' | 'uncertain';
}

export interface VisionDebugCard {
  seat_id: string;
  box: RoiBox;
  rank: string | null;
  suit: CardSuit | null;
  color: 'red' | 'black' | null;
  confidence: number;
  glare: boolean;
  occluded: boolean;
}

export interface VisionDebugOverlay {
  frame_w: number;
  frame_h: number;
  viewport: RoiBox;
  zones: VisionDebugZone[];
  cards: VisionDebugCard[];
}

export interface HandState {
  hand_index: number;
  cards: CardItem[];
  total: number;
  is_soft: boolean;
  is_pair: boolean;
  is_busted?: boolean;
  is_split_aces?: boolean;
  is_locked?: boolean;
  can_split?: boolean;
  is_active: boolean;
}

export interface SeatState {
  seat_id: string;
  is_occupied: boolean;
  is_my_box: boolean;
  nickname: string;
  hands: HandState[];
}

export interface DecisionState {
  seat_id: string;
  hand_index: number;
  hand_count: number;
  player_cards: string[];
  player_total: number;
  is_soft: boolean;
  dealer_upcard: string;
  basic_strategy: string;
  deviation_rule: string | null;
  deviation_active: boolean;
  final_decision: string;
}

export interface SideBetLiveMetric {
  ev_pct: number;
  status: 'PASS' | '+EV BET' | 'DISABLED';
}

export interface ShoeSnapshot {
  type: 'shoe_state';
  version: number;
  shoe_id: string;
  started_at: string;
  round_num: number;
  incognito: boolean;
  ruleset_summary: string;
  rules?: {
    decks: number;
    h17: boolean;
    das: boolean;
    late_surrender: boolean;
    bj_payout: BjPayout;
    peek_rule: PeekRule;
    rsa: boolean;
    max_split_hands: number;
  };
  counting_system: CountingSystemId;
  count_mode: CountMode;
  requires_red_7_color: boolean;
  total_cards: number;
  cards_remaining: number;
  decks_remaining: number;
  penetration_pct: number;
  running_count: number;
  true_count: number;
  live_edge_pct: number;
  recommended_units: number;
  recommended_bet: number;
  unit_size: number;
  wong_action: 'PLAY' | 'SIT_OUT';
  wong_out_enabled: boolean;
  wong_out_threshold: number;
  remaining_shoe_ev: number;
  hands_played: number;
  cumulative_theoretical_ev: number;
  rank_counts: Record<string, number>;
  side_bets: {
    insurance: SideBetLiveMetric;
    twenty_one_plus_three: SideBetLiveMetric;
    perfect_pairs: SideBetLiveMetric;
  };
  table: {
    dealer_cards: CardItem[];
    dealer_busted?: boolean;
    active_seats: string[];
    my_seats: string[];
    active_my_seat: string;
    active_hand_index: number;
    seats: Record<string, SeatState>;
  };
  decision: DecisionState | null;
  ocr_status: {
    state: 'IDLE' | 'RUNNING' | 'PAUSED' | 'MANUAL';
    last_latency_ms: number;
    confidence: number;
    nickname_warning: string | null;
  };
  connected_companions: number;
  companion_read_only: boolean;
  can_undo: boolean;
  calibration_id: string;
  player_nickname: string;
}

export interface OcrAlertEvent {
  type: 'ocr_alert';
  code: string;
  seat_id: string | null;
  confidence: number;
  message: string;
}

export interface SessionLogRow {
  id: string;
  started_at: string;
  ended_at: string;
  ruleset_summary: string;
  counting_system: string;
  hands_played: number;
  theoretical_ev: number;
  actual_net_pnl: number | null;
  notes: string | null;
}

export interface AuthStatusResponse {
  is_localhost: boolean;
  pin_enabled: boolean;
  authenticated: boolean;
  lan_url: string;
  current_pin?: string;
  qr_url?: string;
}

export interface SideBetConfig {
  studio: StudioType;
  perfect_pairs: PerfectPairsPaytable;
  twenty_one_plus_three: TwentyOnePlusThreePaytable;
  insurance_enabled: boolean;
}
