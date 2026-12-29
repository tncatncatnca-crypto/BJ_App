import type {
  AuthStatusResponse,
  AutoDetectResponse,
  BaselineMathRequestPayload,
  BaselineMathResponse,
  BetSpreadProfile,
  CountingSystemMeta,
  RoiBox,
  RoiCalibration,
  RulePreset,
  SessionLogRow,
  ShoeSnapshot,
  SideBetPaytable,
  SideBetThresholdsResponse,
} from '../types/blackjack';

const TOKEN_STORAGE_KEY = 'bj_ap_lan_token';

export const API_BASE_URL: string = (import.meta.env.VITE_API_URL ?? '').trim().replace(/\/+$/, '');

export function apiUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return API_BASE_URL ? `${API_BASE_URL}${normalized}` : normalized;
}

export function getStoredLanToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredLanToken(token: string | null): void {
  try {
    if (token) sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    else sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage restriction
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredLanToken();
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const resp = await fetch(apiUrl(path), { ...init, headers });
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.detail) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // keep default detail
    }
    const err = new Error(detail) as Error & { status?: number };
    err.status = resp.status;
    throw err;
  }
  return resp.json() as Promise<T>;
}

export interface HealthResponse {
  status: string;
  shoe_id: string;
  version: number;
  ocr_state: string;
}

export const api = {
  health: async (timeoutMs = 2000): Promise<HealthResponse> => {
    const controller = new AbortController();
    const timer = globalThis.setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await apiFetch<HealthResponse>('/api/health', {
        cache: 'no-store',
        signal: controller.signal,
      });
    } finally {
      globalThis.clearTimeout(timer);
    }
  },
  authStatus: () => apiFetch<AuthStatusResponse>('/api/auth/status'),
  verifyPin: async (pin: string) => {
    const res = await apiFetch<{ token: string; expires_in_sec: number }>('/api/auth/verify-pin', {
      method: 'POST',
      body: JSON.stringify({ pin }),
    });
    setStoredLanToken(res.token);
    return res;
  },
  configurePin: (payload: { enabled: boolean; pin?: string; rotate?: boolean }) =>
    apiFetch<{ pin_enabled: boolean; lan_url: string; current_pin: string | null; qr_url: string | null }>(
      '/api/auth/pin-config',
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  getSettings: () => apiFetch<Record<string, unknown>>('/api/settings'),
  updateSettings: (payload: Record<string, unknown>) =>
    apiFetch<Record<string, unknown>>('/api/settings', { method: 'PUT', body: JSON.stringify(payload) }),

  getSystems: () => apiFetch<{ systems: CountingSystemMeta[] }>('/api/systems'),

  listRulePresets: () => apiFetch<{ items: RulePreset[] }>('/api/presets/rules'),
  saveRulePreset: (preset: Partial<RulePreset>, id?: string) =>
    apiFetch<RulePreset>(id ? `/api/presets/rules/${id}` : '/api/presets/rules', {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(preset),
    }),
  deleteRulePreset: (id: string) =>
    apiFetch<{ deleted: boolean }>(`/api/presets/rules/${id}`, { method: 'DELETE' }),

  listSpreads: () => apiFetch<{ items: BetSpreadProfile[] }>('/api/presets/spreads'),
  saveSpread: (spread: Partial<BetSpreadProfile>, id?: string) =>
    apiFetch<BetSpreadProfile>(id ? `/api/presets/spreads/${id}` : '/api/presets/spreads', {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(spread),
    }),

  listSideBets: () => apiFetch<{ items: SideBetPaytable[] }>('/api/presets/side-bets'),
  saveSideBet: (pt: Partial<SideBetPaytable>, id?: string) =>
    apiFetch<SideBetPaytable>(id ? `/api/presets/side-bets/${id}` : '/api/presets/side-bets', {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(pt),
    }),

  listCalibrations: () => apiFetch<{ items: RoiCalibration[] }>('/api/presets/calibrations'),
  saveCalibration: (cal: Partial<RoiCalibration>, id?: string) =>
    apiFetch<RoiCalibration>(id ? `/api/presets/calibrations/${id}` : '/api/presets/calibrations', {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(cal),
    }),

  getTemplates: () => apiFetch<{ templates: Record<string, string[]> }>('/api/vision/templates'),
  captureCardTemplate: async (frameBlob: Blob, studio: string, rank: string, roi: RoiBox) => {
    const fd = new FormData();
    fd.append('frame', frameBlob, 'frame.jpg');
    fd.append('studio', studio);
    fd.append('rank', rank);
    fd.append('roi_json', JSON.stringify(roi));
    return apiFetch<{ studio: string; rank: string; saved: boolean }>('/api/vision/capture-template', {
      method: 'POST',
      body: fd,
    });
  },
  autoDetectTable: async (frameBlob: Blob, studio: string, nickname: string) => {
    const fd = new FormData();
    fd.append('frame', frameBlob, 'frame.jpg');
    fd.append('studio', studio);
    fd.append('nickname', nickname);
    return apiFetch<AutoDetectResponse>('/api/vision/auto-detect', {
      method: 'POST',
      body: fd,
    });
  },

  fetchBaselineMath: (payload: BaselineMathRequestPayload) =>
    apiFetch<BaselineMathResponse>('/api/math/baseline', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  computeBaseline: (payload: Record<string, unknown>) =>
    apiFetch<BaselineMathResponse>('/api/math/baseline', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  computeSideBetThresholds: (payload: Record<string, unknown>) =>
    apiFetch<SideBetThresholdsResponse>('/api/math/side-bet-thresholds', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getShoeState: () => apiFetch<ShoeSnapshot>('/api/shoe/state'),
  startShoe: (payload: Record<string, unknown>) =>
    apiFetch<{ shoe_id: string; version: number; starting_cards: number; snapshot: ShoeSnapshot }>(
      '/api/shoe/start',
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  endShoe: (payload: { shoe_id?: string; actual_net_pnl?: number | null; notes?: string }) =>
    apiFetch<{ logged: boolean; session_id: string | null; theoretical_ev: number }>('/api/shoe/end', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listSessions: () =>
    apiFetch<{
      items: SessionLogRow[];
      summary: {
        total_sessions: number;
        total_hands: number;
        total_theoretical_ev: number;
        total_actual_net: number;
      };
    }>('/api/sessions'),
  deleteSession: (id: string) =>
    apiFetch<{ deleted: boolean }>(`/api/sessions/${id}`, { method: 'DELETE' }),
  wipeSessions: (includePresets: boolean) =>
    apiFetch<{ deleted_sessions: number; deleted_presets: number; vacuumed: boolean }>(
      `/api/sessions?include_presets=${includePresets ? 'true' : 'false'}`,
      { method: 'DELETE' }
    ),

  chatStatus: () => apiFetch<{ configured: boolean; model: string }>('/api/chat/status'),
};

export interface ChatMessagePayload {
  role: 'user' | 'assistant';
  content: string;
}

export async function streamChat(
  messages: ChatMessagePayload[],
  includeContext: boolean,
  onDelta: (chunk: string) => void,
  signal?: AbortSignal
): Promise<void> {
  const token = getStoredLanToken();
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const resp = await fetch(apiUrl('/api/chat/stream'), {
    method: 'POST',
    headers,
    body: JSON.stringify({ messages, include_context: includeContext }),
    signal,
  });

  if (!resp.ok) {
    let detail = `Chat request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.detail) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // keep default detail
    }
    throw new Error(detail);
  }

  if (!resp.body) {
    throw new Error('Streaming response body is unavailable.');
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const lines = buffer.split('\n');
    buffer = lines.pop() ?? '';

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line.startsWith('data:')) continue;
      const payload = line.slice(5).trim();
      if (payload === '[DONE]') return;
      let parsed: { delta?: string; error?: string };
      try {
        parsed = JSON.parse(payload);
      } catch {
        continue;
      }
      if (parsed.error) {
        throw new Error(parsed.error);
      }
      if (parsed.delta) {
        onDelta(parsed.delta);
      }
    }
  }
}
