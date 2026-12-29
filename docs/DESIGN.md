# System Design Document — Online Blackjack Advantage Play Assistant (MVP)

**Status:** Drafted from approved [PRD.md](./PRD.md)  
**Target Runtime:** Single local Linux machine, started with two commands (Python FastAPI backend + React/Vite frontend), zero Docker, zero cloud services.

---

## 1. System Overview

The application runs entirely on the user's Linux machine. The desktop browser hosts the main dark-mode workspace and captures the live-dealer blackjack window via the browser Screen Capture API (`getDisplayMedia`). Raw video frames are sampled in memory and streamed over a dedicated binary WebSocket (`/ws/vision`) to the local Python FastAPI service, where OpenCV template matching and HSV color checks read cards strictly in RAM and discard each frame immediately. Confirmed card events update the single authoritative in-memory shoe engine inside FastAPI, which recalculates counts, live EV, optimal bet sizing, side-bet edges, and Basic Strategy vs. Deviation decisions in under 5 milliseconds, then broadcasts the updated state over `/ws/session` to both the desktop browser and any connected LAN tablet/mobile companion.

```text
+------------------------------------------+      +--------------------------------------+
|          Desktop Browser (Linux)         |      |    Mobile / Tablet Companion (LAN)   |
|  - Live Dashboard & Hotkeys              |      |  - Responsive Touch Manual Pad       |
|  - ROI Calibration Overlay               |      |  - Live Counts, Bet Units, Decisions |
|  - getDisplayMedia -> OffscreenCanvas    |      |  - PIN / QR Unlock Gate (Optional)   |
+-------------------+----------------------+      +------------------+-------------------+
                    |  1. REST (/api/*)                              |  1. REST (/api/*)
                    |  2. Live Sync WS (/ws/session)                 |  2. Live Sync WS (/ws/session)
                    |  3. RAM-Only Frames WS (/ws/vision)            |     (No video upload)
                    v                                                v
+----------------------------------------------------------------------------------------+
|                       React + TypeScript + Vite Dev/Static Server                      |
|                    Binds 0.0.0.0:5173  (Proxies /api & /ws -> :8000)                   |
+-------------------------------------------+--------------------------------------------+
                                            | Localhost IPC (HTTP + WS)
                                            v
+----------------------------------------------------------------------------------------+
|                    Python FastAPI Service (Binds 0.0.0.0:8000)                         |
|                                                                                        |
|  +---------------------------+    +----------------------------+   +----------------+  |
|  |   RAM-Only Vision Engine  |    |   Authoritative Shoe Room  |   |  Math Engine   |  |
|  | - OpenCV Template Match   |--->| - Single Active Shoe State |<->| - Pre-Computed |  |
|  | - HSV Red/Black 7 Check   |    | - Monotonic State Version  |   |   Numba Tables |  |
|  | - 2-3 Frame Stability     |    | - Multi-Client Broadcast   |   | - Index Lookup |  |
|  | - RapidOCR (Nicknames)    |    | - Undo / In-Place Edit Log |   | - Side-Bet     |  |
|  | - Zero Disk Writes        |    | - LAN PIN Token Validator  |   |   Combinatorics|  |
|  +---------------------------+    +-------------+--------------+   +----------------+  |
+-------------------------------------------------|--------------------------------------+
                                                  | Presets, Calibrations, Session Summaries Only
                                                  v
                                    +---------------------------+
                                    |    Local SQLite File      |
                                    |  backend/data/app.db      |
                                    +---------------------------+
```

**Two-Command Local Startup (Linux):**
1. Backend: `uvicorn app.main:app --host 0.0.0.0 --port 8000` (inside `backend/`).
2. Frontend: `npm run dev -- --host 0.0.0.0 --port 5173` (inside `frontend/`, with Vite proxying `/api` and `/ws` to `http://127.0.0.1:8000`).

---

## 2. Screens and Navigation Flow

### Navigation Flow

```text
  [1. Pre-Shoe Setup & Presets]  <----(Edit Rules / New Shoe)---->  [3. Live Shoe Dashboard]
          |                                                            |        |        |
          | (Configure ROIs)                                           |        |        |
          v                                                            v        |        v
  [2. ROI Calibration Overlay] <----(Re-calibrate)---------------------+        |  [5. Session History
          (Modal on Desktop)                                                    |      & Privacy]
                                                                                v
                                                                 [4. Manual Numpad & Box View]
                                                             (Embedded on Desktop / Fullscreen on LAN)
```

- Desktop users start on **Pre-Shoe Setup** (or jump straight into **Live Shoe** using their last active preset).
- **ROI Calibration** opens as a fullscreen overlay whenever the user configures or adjusts Evolution/Pragmatic capture boxes.
- On desktop, the **Manual Numpad & Box Override** panel sits inline inside the Live Dashboard for instant clicks/hotkeys. On phones/tablets opening the LAN URL, the UI automatically adapts into the streamlined **Manual Companion View** (gated by the PIN screen if LAN PIN is enabled).
- **Session History & Privacy** is reachable from the top navigation bar at any time without dropping an active shoe.

### Wireframe 1: Pre-Shoe Setup & Rule/Spread Presets

```text
+--------------------------------------------------------------------------------------+
| [LOGO] BJ Assistant | [Setup*] [Live Shoe] [History] | [Incognito: OFF] [LAN PIN: ON]|
+--------------------------------------------------------------------------------------+
| PRESET BAR: [ Evolution 8D S17 v ]  [Save] [Save As] [Delete]                        |
+---------------------------------------------------+----------------------------------+
| TABLE RULES & SYSTEM                              | BASELINE MATH PREVIEW (< 5 ms)   |
|  Decks: [4] [6] [8*]    Penetration: [====o-] 75% |  Base House Edge:   -0.42%       |
|  Soft 17: [S17*] [H17]  Payout: [3:2*] [6:5]      |  Expected EV / hr:  +$48.60      |
|  [x] DAS  [x] Late Surr [ ] ENHC  [x] RSA (Max 4) |  Risk of Ruin:       3.4%        |
|  System: [Hi-Lo v]  (Mode: True Count)            |  Avg Bet:           $42.10       |
|  Player Nickname: [ Grinder99            ]        |  Playing Hands/hr:   68 / 100    |
|                                                   +----------------------------------+
| BANKROLL & BET SPREAD (Units by TC / RC)          | SIDE-BET PAYTABLES               |
|  Bankroll: [$10,000]  Unit: [$25]  Hands/hr: [100]|  Preset: [Evolution Default v]   |
|  Neg Count: (o) Wong Out <= [-2]  ( ) 1-Unit Min  |  Perfect Pairs: 25 / 12 / 6 :1   |
|  TC<=0:[1] +1:[2] +2:[4] +3:[6] +4:[8] +5+:[12]   |  21+3: 100 / 40 / 30 / 10 / 5 :1 |
|                                                   |  [Customize Paytables...]        |
+---------------------------------------------------+----------------------------------+
| [ Calibrate Screen ROIs... ]                            [   START LIVE SHOE  -->   ] |
+--------------------------------------------------------------------------------------+
```

### Wireframe 2: ROI Calibration Overlay (Desktop)

```text
+--------------------------------------------------------------------------------------+
| ROI CALIBRATION OVERLAY  Preset: [Evolution 1080p v] [Auto-Detect Table & Seats] [Save & OK]|
+--------------------------------------------------------------------------------------+
|  +--------------------------------------------------------------------------------+  |
|  |                     LIVE CAPTURED TABLE PREVIEW (1080p)                        |  |
|  |                              +------------------+                              |  |
|  |                              |  DEALER CARDS    |  <-- draggable/resizable box |  |
|  |                              +------------------+                              |  |
|  |                                                                                |  |
|  |   +-------+  +-------+  +-------+  +-------+  +-------+  +-------+  +-------+  |  |
|  |   |Seat 1 |  |Seat 2 |  |Seat 3 |  |Seat 4 |  |Seat 5 |  |Seat 6 |  |Seat 7 |  |  |
|  |   |[Cards]|  |[Cards]|  |[Cards]|  |[Cards]|  |[Cards]|  |[Cards]|  |[Cards]|  |  |
|  |   |[Nick ]|  |[Nick ]|  |[Nick ]|  |[Nick ]|  |[Nick ]|  |[Nick ]|  |[Nick ]|  |  |
|  |   +-------+  +-------+  +-------+  +-------+  +-------+  +-------+  +-------+  |  |
|  +--------------------------------------------------------------------------------+  |
|  Detected Nickname Match: "Grinder99" -> Seat 4 (99% match) | OCR Test: 18 ms/frame  |
+--------------------------------------------------------------------------------------+
```

### Vision Auto-Calibration, Card Segmentation & Nickname OCR (Task 8.1)

- **Auto-detect (`backend/app/vision/table_detector.py`, RAM-only):** (1) trim flat letterbox bars, (2) locate the dark bottom `BALANCE / TOTAL BET` bar (its horizontal extent is the viewport width, which ignores sidebars; RapidOCR text anchors confirm it when available) and derive the viewport from it, (3) fall back to felt-colour bounds, then to the trimmed content box, (4) map the studio layout (normalized to the viewport) into frame-normalized ROIs, (5) read the 7 nickname plates, flag occupied seats and match the configured nickname. Exposed as `POST /api/vision/auto-detect` (localhost only) and as an automatic pre-scan on `/ws/vision` (sends `auto_calibration`) when the selected calibration is not `locked`.
- **Cards (`card_recognizer.py`):** white-blob segmentation (card-shape validated, fanned/overlapped 2–4+ card strips split by rank-corner ink clusters) -> top-left rank corner crop -> hybrid score: multi-scale template match, with a RapidOCR fallback on a binarized 2x-upscaled rank crop when the template score is low. `Grab Card Template from ROI` stores that same detected corner.
- **Nicknames (`nickname_ocr.py`):** 2x bicubic upscale + luminance / yellow-channel contrast variants before RapidOCR; best variant wins; rapidfuzz match.

### Robust Card Reading, Suits, Adaptive Zones & PiP Debug Preview (Task 8.2)

- **Zero-read root-cause fixes:** (a) `detect_game_viewport` follows the documented order — HUD bar first, felt second (felt hue range widened to cover green, teal and blue felts), trimmed content box last; (b) a new `/ws/vision` connection always starts with a fresh, un-paused vision state (a stale pause no longer survives reconnects); (c) the browser capture keeps the source aspect ratio when downscaling to ≤ 1920×1080; (d) cards are discovered **table-wide** — white card blobs are segmented once over the whole viewport and assigned to the nearest dealer/seat zone (zones act as priors with a padded catchment area), so slightly misaligned ROIs no longer drop every card.
- **Glare preprocessing (`card_recognizer.py`):** a card whose first-pass confidence is below threshold is re-read once on an enhanced corner crop (CLAHE on the LAB L-channel + specular-glare inpainting on the small corner patch only). Clean frames take no extra time.
- **Suits:** the top-left corner cluster is split into rank glyph and suit pip. The suit is classified from colour (red → ♥/♦, black → ♠/♣) plus shape (procedurally drawn baseline suit templates + solidity/lobe features). Every `DetectedCard` and confirmed card event carries `suit` (`'S'|'H'|'D'|'C'|null`) and `suit_confidence`. Shoe card events store the suit, and it is shown everywhere a card is rendered.
- **Consensus (`pipeline.py`):** per seat, a rolling 5-frame window of hand reads. A hand signature commits with ≥ 3 agreeing votes, or immediately when every card is ≥ 0.90 confidence. Reads below 0.55 vote but never commit alone. Only newly added cards are counted (multiset diff, as in Task 8.1).
- **Adaptive zones:** about every 4 s (or immediately on resize) the pipeline runs a cheap felt-bounds probe; locked calibrations are left untouched. Default Evolution physical geometry places `DEALER` on the upper-center felt (`y≈0.46`) and `S1–S7` along the lower curved betting arc (`x∈[0.11,0.88]`, inset from left discard tray and right dealing shoe). Top-right digital HUD badges (`Dealer's Hand` & `Your Hand`) act strictly as a **secondary cross-validator** for the Dealer and active `My Box`, never replacing multi-seat physical felt tracking.
- **PiP debug preview & inline ROI editing:** `/ws/vision?debug=1` (or `{type:"set_debug"}`) adds a metadata-only `debug` block to `frame_ack`. `VisionPreviewPip.tsx` renders a resizable (S/M/L presets + corner drag) canvas overlay with non-overlapping per-seat labels (`Seat 4: 4♥ 8♠ [92%]`), yellow glare / red occlusion borders, and an **Edit ROIs** mode that lets the user drag/resize `DEALER` and `S1–S7` directly on the live feed and save them as a locked calibration. Per-seat ROI pixel-diff caching keeps steady-state latency well under 150 ms/frame.

### Wireframe 3: Live Shoe & Decision/Deviation Dashboard (Desktop Stealth View)

```text
+--------------------------------------------------------------------------------------+
| [Setup] [Live*] [History] | [OCR: LIVE 22ms] [Pause] [New Shoe] | [LAN: 1] [Incog]   |
+--------------------------------------------------------------------------------------+
| SHOE: 248/416 left (4.77 decks) [======-----] | RC: +11 | TC: +2.3 | EDGE: +0.78%    |
| BET NOW: 4 UNITS ($100)  |  REM SHOE EV: +$26.40  |  WONG STATUS: PLAY               |
+--------------------------------------------------------------------------------------+
| SIDE BETS:  [Insurance: PASS]   [21+3: PASS (-3.1%)]   [Perfect Pairs: +EV BET +1.4%]|
+--------------------------------------------+-----------------------------------------+
| ACTIVE TABLE BOXES (Click card to edit)    | TURN DECISION (My Seat 4 - Hand 1/1)    |
|  Dealer Upcard:  [ 10 ]                    |  Hand: 16 (10, 6) vs Dealer 10          |
|                                            |  Basic Strategy:  HIT                   |
|  Seat 1 (Other): [ 4 ][ 9 ]                |  Active Index:    STAND at TC >= 0 (I18)|
| *Seat 4 (MY BOX):[ 10][ 6 ]  <-- ACTIVE    |  +-----------------------------------+  |
|  Seat 6 (Other): [ K ][ 7 ]                |  |       FINAL DECISION: STAND       |  |
|                                            |  +-----------------------------------+  |
|  [+ Add Split]  [Mark My Box]  [Clear Rnd] |  Manual Override / Hotkey Pad (2-A):    |
|                                            |  [2][3][4][5][6][7][8][9][10][J][Q][K][A]|
|  Status: Nickname "Grinder99" on Seat 4    |  Target: [Dealer] [My Box*] [Other]     |
|                                            |  [ Undo Last Card (Z) ] [ Clear Hand ]  |
+--------------------------------------------+-----------------------------------------+
```

*(When the active counting system is **Red 7**, the `[7]` button splits into `[Red 7 (+1)]` and `[Blk 7 (0)]`.)*

### Wireframe 4: Manual Numpad / Box Override View (LAN Mobile/Tablet Companion)

```text
+-----------------------------------+
| [LAN SYNCED]  TC: +2.3 | RC: +11  |
| 248 left (4.8d) | BET: 4U ($100)  |
+-----------------------------------+
| [  FINAL DECISION: STAND  ]       |
| 16 vs 10 | Dev: Stand @ TC >= 0   |
| Side Bets: [INS:Pass][PP:+EV BET] |
+-----------------------------------+
| TARGET: [Dealer] [My*] [Other]    |
| D:[10]  My:[10][6]  Oth:[4][9][K] |
+-----------------------------------+
|  [ 2 ]   [ 3 ]   [ 4 ]   [ 5 ]    |
|  [ 6 ]   [ 7 ]   [ 8 ]   [ 9 ]    |
|  [ 10]   [ J ]   [ Q ]   [ K ]    |
|  [ A ]  [Undo]  [Next Rnd][Reset] |
+-----------------------------------+
```

*(If LAN PIN protection is enabled, mobile clients first see a minimal 6-digit PIN entry keypad or auto-unlock when opening the desktop's QR code URL.)*

### Wireframe 5: Session History & Privacy Controls

```text
+--------------------------------------------------------------------------------------+
| [Setup] [Live] [History*] | [Incognito / No-Log: OFF] | [ WIPE ALL HISTORY ]         |
+--------------------------------------------------------------------------------------+
| SUMMARY:  Total Sessions: 14  |  Hands: 2,840  |  Theo EV: +$612.00 | Net: +$495.00  |
+--------------------------------------------------------------------------------------+
| Date       | Ruleset           | System  | Hands | Theo EV  | Actual Net | Actions   |
|------------|-------------------|---------|-------|----------|------------|-----------|
| 2026-12-01 | 8D S17 DAS 75%    | Hi-Lo   |  210  | +$54.20  |   +$125.00 | [Delete]  |
| 2026-11-30 | 6D H17 DAS 80%    | Zen     |  185  | +$61.80  |    -$75.00 | [Delete]  |
| 2026-11-29 | 8D S17 ENHC 70%   | Red 7   |  140  | +$22.40  |    +$50.00 | [Delete]  |
+--------------------------------------------------------------------------------------+
| LAN COMPANION SETTINGS:  URL: http://192.168.1.42:5173   [Show QR]  PIN: [482915]    |
+--------------------------------------------------------------------------------------+
```

---

## 3. Data Model (Single-File SQLite)

All persistent state lives in a single SQLite file (`backend/data/app.db`) initialized automatically on startup. **No raw frames, card screenshots, or per-hand card histories are stored in SQLite.**

| Table | Key Fields & Types | Purpose |
| :--- | :--- | :--- |
| **`rule_presets`** | `id` (TEXT PK UUID), `name` (TEXT UNIQUE), `decks` (INT: 4/6/8), `penetration_pct` (REAL: 50–85), `h17` (BOOL), `das` (BOOL), `late_surrender` (BOOL), `bj_payout` (TEXT: `'3:2'`/`'6:5'`), `peek_rule` (TEXT: `'us_peek'`/`'enhc'`), `rsa` (BOOL), `max_split_hands` (INT: 2–4), `counting_system` (TEXT: `'hi_lo'`/`'wong_halves'`/`'zen'`/`'ko'`/`'tko'`/`'red_7'`), `bankroll` (REAL), `unit_size` (REAL), `hands_per_hour` (INT), `wong_out_enabled` (BOOL), `wong_out_threshold` (REAL), `player_nickname` (TEXT), `bet_spread_id` (TEXT FK), `side_bet_paytable_id` (TEXT FK), `created_at` (TEXT ISO8601), `updated_at` (TEXT) | Stores reusable casino table configurations and player defaults. |
| **`bet_spread_profiles`** | `id` (TEXT PK), `name` (TEXT UNIQUE), `count_mode` (TEXT: `'true_count'`/`'running_count'`), `ramp_json` (TEXT JSON array of `{min_count, units}` pairs), `created_at` (TEXT), `updated_at` (TEXT) | Stores custom bet ramps decoupled from table rules so users can mix and match. |
| **`side_bet_paytables`** | `id` (TEXT PK), `name` (TEXT UNIQUE), `studio_preset` (TEXT: `'evolution'`/`'pragmatic'`/`'custom'`), `perfect_pairs_json` (TEXT JSON: `{perfect, colored, mixed}` multipliers), `twenty_one_plus_three_json` (TEXT JSON: `{suited_trips, straight_flush, three_of_a_kind, straight, flush}` multipliers), `insurance_enabled` (BOOL), `is_default` (BOOL), `updated_at` (TEXT) | Ships seeded with Evolution/Pragmatic defaults (`25/12/6` and `100/40/30/10/5`) plus user custom overrides. |
| **`roi_calibrations`** | `id` (TEXT PK), `name` (TEXT UNIQUE), `studio` (TEXT: `'evolution'`/`'pragmatic'`/`'custom'`), `ref_width` (INT, e.g. 1920), `ref_height` (INT, e.g. 1080), `dealer_roi_json` (TEXT JSON `{x,y,w,h}` normalized 0.0–1.0), `seats_roi_json` (TEXT JSON array of 7 `{seat_index, cards_roi, nickname_roi}`), `is_default` (BOOL), `updated_at` (TEXT) | Stores studio layout presets and user-dragged bounding boxes in resolution-independent normalized coordinates. Task 8.1 adds a nullable `meta_json` column (added via `ALTER TABLE` on existing DBs) holding `{viewport, auto_detected, locked, dealer_digital_roi, detection_confidence}`; `locked=true` means a manually fine-tuned override that suppresses the automatic pre-scan. |
| **`session_logs`** | `id` (TEXT PK), `started_at` (TEXT), `ended_at` (TEXT), `ruleset_summary` (TEXT), `counting_system` (TEXT), `hands_played` (INT), `theoretical_ev` (REAL), `actual_net_pnl` (REAL NULL), `notes` (TEXT NULL) | One summary row per completed shoe (skipped completely when Incognito mode is enabled). |
| **`app_settings`** | `key` (TEXT PK), `value` (TEXT JSON) | Lightweight key-value store for `lan_pin_enabled`, `lan_pin_hash`, `ocr_confidence_min` (default `0.82`), `audio_alerts_enabled`, `incognito_default`, and `companion_read_only`. |

---

## 4. API & Real-Time Protocol (React ↔ Python FastAPI)

### 4.1 REST Endpoints (Setup, Presets, Session Lifecycle, Auth)

1. **`POST /api/math/baseline`** — Instant pre-shoe baseline EV/hr, RoR, and TC distribution preview (< 5 ms).

```json
// Request
{
  "decks": 8,
  "penetration_pct": 75.0,
  "h17": false,
  "das": true,
  "late_surrender": true,
  "bj_payout": "3:2",
  "peek_rule": "us_peek",
  "rsa": true,
  "max_split_hands": 4,
  "counting_system": "hi_lo",
  "bankroll": 10000,
  "unit_size": 25,
  "hands_per_hour": 100,
  "wong_out_enabled": true,
  "wong_out_threshold": -2.0,
  "bet_ramp": [
    {"min_count": -99, "units": 1},
    {"min_count": 1, "units": 2},
    {"min_count": 2, "units": 4},
    {"min_count": 3, "units": 6},
    {"min_count": 4, "units": 8},
    {"min_count": 5, "units": 12}
  ]
}

// Response (200 OK)
{
  "base_house_edge_pct": -0.42,
  "ev_per_hour": 48.60,
  "ev_per_100_hands": 48.60,
  "ror_pct": 3.41,
  "avg_bet": 42.10,
  "hourly_sd": 412.50,
  "play_rate_pct": 68.4,
  "compute_ms": 1.8,
  "tc_distribution": [
    {"tc": -2, "freq_pct": 11.2, "edge_pct": -1.42},
    {"tc": 0, "freq_pct": 24.8, "edge_pct": -0.42},
    {"tc": 2, "freq_pct": 9.6, "edge_pct": 0.64}
  ]
}
```

2. **`POST /api/shoe/start`** — Initializes the single authoritative in-memory shoe engine and broadcasts the initial snapshot over `/ws/session`.

```json
// Request
{
  "rule_preset_id": "preset-evo-8d",
  "calibration_id": "cal-evo-1080p",
  "incognito": false,
  "overrides": { "player_nickname": "Grinder99" }
}

// Response (200 OK)
{
  "shoe_id": "shoe-9f3a12",
  "version": 1,
  "starting_cards": 416,
  "initial_running_count": 0,
  "incognito": false
}
```

3. **`POST /api/shoe/end`** — Closes the active shoe and writes one summary row to `session_logs` (unless `incognito` is true).

```json
// Request
{ "shoe_id": "shoe-9f3a12", "actual_net_pnl": 125.0, "notes": "Clean 8D shoe" }

// Response (200 OK)
{ "logged": true, "session_id": "sess-71c80a", "theoretical_ev": 54.20 }
```

4. **CRUD Endpoints:** `GET/POST/PUT/DELETE` for `/api/presets/rules`, `/api/presets/spreads`, `/api/presets/side-bets`, `/api/presets/calibrations`, plus `GET /api/sessions` and `DELETE /api/sessions?include_presets=false`.
5. **LAN Auth Endpoints:** `POST /api/auth/pin-config` (localhost only: enable/disable PIN, rotate 6-digit PIN, return LAN URL + QR pairing payload) and `POST /api/auth/verify-pin`:

```json
// Request
{ "pin": "482915" }

// Response (200 OK)
{ "token": "eyJ0b2tlbiI6Imxhbi1zZXNzaW9uIn0...", "expires_in_sec": 43200 }
```

### 4.2 Real-Time Session WebSocket (`/ws/session`)

Shared by the desktop browser and all LAN companion devices. Non-localhost clients supply `?token=<token>` (when PIN is enabled). Every state mutation increments `version` and broadcasts the full compact `shoe_state` snapshot (< 3 KB) to all connected clients.

**Client → Server (`manual_card` example):**
```json
{
  "type": "manual_card",
  "seat_id": "seat_4",
  "hand_index": 0,
  "rank": "6",
  "color": null,
  "source": "tablet_manual"
}
```
*(Other client events: `undo_card`, `edit_card` `{card_event_id, new_rank, new_color}`, `new_round`, `new_shoe`, `toggle_my_box` `{seat_id}`, `add_split_hand` `{seat_id}`, `resume_ocr`.)*

**Server → All Clients (`shoe_state` broadcast):**
```json
{
  "type": "shoe_state",
  "version": 47,
  "shoe_id": "shoe-9f3a12",
  "incognito": false,
  "counting_system": "hi_lo",
  "count_mode": "true_count",
  "cards_remaining": 248,
  "decks_remaining": 4.77,
  "running_count": 11,
  "true_count": 2.31,
  "live_edge_pct": 0.78,
  "recommended_units": 4,
  "recommended_bet": 100.0,
  "wong_action": "PLAY",
  "remaining_shoe_ev": 26.40,
  "side_bets": {
    "insurance": { "ev_pct": -4.2, "status": "PASS" },
    "twenty_one_plus_three": { "ev_pct": -3.1, "status": "PASS" },
    "perfect_pairs": { "ev_pct": 1.4, "status": "+EV BET" }
  },
  "table": {
    "dealer_cards": [{ "id": "ev-45", "rank": "10" }],
    "my_seats": ["seat_4"],
    "seats": {
      "seat_4": {
        "nickname": "Grinder99",
        "hands": [
          {
            "hand_index": 0,
            "cards": [{ "id": "ev-44", "rank": "10" }, { "id": "ev-46", "rank": "6" }],
            "total": 16,
            "is_soft": false,
            "is_active": true
          }
        ]
      }
    }
  },
  "decision": {
    "seat_id": "seat_4",
    "hand_index": 0,
    "basic_strategy": "HIT",
    "deviation_rule": "Stand at TC >= 0 (Illustrious 18)",
    "deviation_active": true,
    "final_decision": "STAND"
  },
  "ocr_status": { "state": "RUNNING", "last_latency_ms": 21, "confidence": 0.96 },
  "connected_companions": 1
}
```

**Server → All Clients (`ocr_alert` broadcast):**
```json
{
  "type": "ocr_alert",
  "code": "LOW_CONFIDENCE_PAUSE",
  "seat_id": "seat_4",
  "confidence": 0.61,
  "message": "Card glare or occlusion on Seat 4. Auto-counting paused—tap rank to enter manually."
}
```

### 4.3 Dedicated Vision Binary WebSocket (`/ws/vision`, Desktop Only)

To avoid blocking `/ws/session` with image bytes and prevent frame queue buildup:
1. A browser **Web Worker timer** ticks at 4–5 FPS (avoiding Chromium background-tab throttling when the casino window has focus).
2. The desktop app draws the `getDisplayMedia` `<video>` frame onto an `OffscreenCanvas`, checks a fast grayscale pixel diff across the calibrated ROIs, and skips sending if the table is visually static.
3. When motion is detected and no prior frame is in flight (**1-in-flight backpressure**), the browser encodes the frame in memory as JPEG (quality 88) and sends the raw binary `ArrayBuffer` over `/ws/vision`.
4. FastAPI decodes the bytes strictly in RAM (`np.frombuffer` + `cv2.imdecode`), runs OpenCV multi-scale template matching + HSV color check on the card ROIs (and `RapidOCR` on nickname ROIs only at startup or on seat change), immediately lets the frame buffer go out of scope, and replies with a lightweight `frame_ack` JSON:

```json
{
  "type": "frame_ack",
  "seq": 1082,
  "process_ms": 19.4,
  "confirmed_cards": [{ "seat_id": "seat_4", "rank": "6", "color": "black", "confidence": 0.95 }],
  "nickname_seat_map": { "seat_4": "Grinder99" }
}
```
Any newly confirmed card (stable across 2–3 consecutive frames and not already present in that seat's current hand slot) is fed directly into the authoritative shoe engine, triggering an immediate `/ws/session` broadcast.

---

## 5. Guardrails and Edge Cases

| Edge Case / Guardrail | Where Computed | Behavior & What the User Sees |
| :--- | :--- | :--- |
| **1. OCR Low Confidence / Glare / Occlusion** | Backend Vision Engine (per-seat consensus buffer, Task 8.2) | **Per-seat, non-blocking.** Low-confidence reads are re-tried on a CLAHE/glare-inpainted crop and then vote in a 5-frame per-seat consensus window; they never commit alone, so nothing is counted silently. Only the affected seat is held (`uncertain`, amber in the UI and PiP) while the dealer and other seats keep counting. After the seat stays uncertain for ≥ 2 s (time-based, frame-rate independent) with cards present, the backend emits a per-seat `ocr_alert` (`SEAT_UNCERTAIN`) and the UI focuses the manual numpad for that seat. There is no automatic table-wide pause; the manual **Pause/Resume OCR** button remains. |
| **2. Nickname Not Found on Table** | Backend Vision Engine (`RapidOCR` + `rapidfuzz` score `< 75%` across all 7 nickname ROIs) | Displays a non-blocking banner: *"Nickname not detected — counting table cards only."* All cards still update RC/TC normally, and clicking **Mark My Box** on any seat manually assigns it as the user's seat for turn decisions. |
| **3. Dropped or Minimized Screen Stream** | Frontend (`MediaStreamTrack.onended` event) | Immediately switches the desktop dashboard to **Manual Mode**, displays a subtle *"Screen capture ended — Manual Mode active"* toast, and preserves exact RC, TC, remaining cards, and active hands without losing state. |
| **4. Mid-Hand Misread or Misclick Recovery** | Backend Authoritative Shoe Room (event-sourced card log for the active shoe) | Clicking **Undo (Z)** pops the latest card event; clicking any rendered card badge opens a 1-tap replacement popover (`edit_card`). FastAPI rebuilds RC, TC, remaining rank counts, side-bet edges, and the active decision in < 2 ms and broadcasts to all devices. |
| **5. Missed Cut Card / Shoe Shuffle Reset** | Frontend button/hotkey (`Shift+R`) → Backend Shoe Engine | Prompts a quick confirm (or single hotkey press) to log the completed shoe (if not Incognito), resets remaining cards to full deck count (208/312/416), resets RC to `0` (or the system's Initial Running Count for KO/Red 7, e.g., `-20` for 6D KO), and clears table boxes. |
| **6. Negative Count Floor vs. Wong-Out** | Backend Math Engine on every `shoe_state` update | When count drops at or below `wong_out_threshold`: in **Wong Out** mode, `wong_action` becomes `"SIT_OUT"` and the bet banner flashes **SIT OUT / LEAVE TABLE**; in **1-Unit Floor** mode, `recommended_units` clamps strictly to `1` (never 0 or negative). |
| **7. Split Hands & ENHC Exposure** | Backend Strategy & Decision Engine | Splitting creates indexed sub-hands (`Hand 1/2`, `Hand 2/2`) up to `max_split_hands`, advancing the active highlight sequentially and enforcing single-card draws on split Aces unless RSA allows resplitting. Under `peek_rule: "enhc"`, strategy tables automatically suppress `-EV` doubles/splits against dealer 10 and Ace (e.g., 11 vs. 10, 8-8 vs. 10/A). |
| **8. Duplicate Frame Reads / Dealing Animations** | Backend Vision Stability Tracker | Each card slot inside a seat ROI requires 2–3 identical consecutive readings before committing. Once committed to that hand slot, subsequent frames showing the same card are ignored until the round clears (`new_round` detected when dealer/player ROIs empty). Task 8.1: stability is tracked per seat/dealer as a card multiset (a change must persist for 2 consecutive frames; only the newly added cards are counted, never re-counted), and a seat with 0 white card blobs for 2 consecutive frames resets cleanly. Empty felt never produces a low-confidence pause because only card-shaped white blobs are scored. |
| **9. Desktop + LAN Companion Overlap** | Backend Authoritative Room (`version` + optional `companion_read_only`) | All inputs serialize cleanly on the FastAPI event loop. The desktop top bar shows connected companion count and provides a 1-click **Read-Only Companion** toggle if the user wants the tablet strictly as a mirror while OCR runs. |

---

## 6. Security and Privacy

1. **Zero-Disk, RAM-Only Video Lifecycle:**
   - Desktop browser captures frames via `getDisplayMedia` into an in-memory `OffscreenCanvas` → `ArrayBuffer` (never saved to `localStorage`, `IndexedDB`, or Downloads).
   - Frames travel strictly over localhost (`127.0.0.1`) via `/ws/vision`.
   - FastAPI decodes `bytes` in RAM via `np.frombuffer` and `cv2.imdecode`, extracts rank labels/floats, and releases the NumPy arrays immediately for garbage collection. No temporary image files, debug dumps, or `cv2.imwrite` calls exist in production code paths.
   - Zero third-party cloud APIs, analytics, or outbound network requests are made at runtime.
2. **Incognito / No-Log Mode:**
   - Toggling **Incognito** sets an in-memory session flag (`incognito: true`). While active, ending a shoe, resetting a shoe, or closing the browser performs zero writes to `session_logs`. An always-visible stealth badge confirms No-Log status.
3. **One-Click History Wipe:**
   - Clicking **Wipe All History** (with optional checkbox *"Also wipe saved presets"*) executes `DELETE FROM session_logs` (and optionally preset tables) followed by SQLite `VACUUM` so deleted session records do not remain in free database pages.
4. **LAN Binding (`0.0.0.0`) & Optional PIN/Token Protection:**
   - Both servers bind `0.0.0.0` so tablets on the same Wi-Fi can reach `http://<linux-lan-ip>:5173`.
   - When **LAN PIN Protection** is enabled, FastAPI generates a random 6-digit PIN (stored hashed in `app_settings` or rotated per startup) and displays a scannable QR code on the desktop.
   - Loopback requests directly from desktop `127.0.0.1` bypass the PIN gate automatically. To prevent proxy-header spoofing when requests pass through Vite's proxy, Vite injects a per-process secret header only when the real TCP peer socket is loopback (`127.0.0.1`/`::1`); any LAN peer IP must present a valid in-memory HMAC bearer token obtained from `POST /api/auth/verify-pin` (rate-limited to 5 attempts per minute to prevent brute force).

---

## 7. Error Handling

| Failure Scenario | Detection | System Recovery & User Feedback |
| :--- | :--- | :--- |
| **OCR fails mid-hand** (corrupt frame, OpenCV exception, or sustained low confidence) | Try/except wrapper around vision pipeline + confidence gate | Backend never crashes the shoe engine; pauses OCR, sends `ocr_alert`, keeps current RC/TC intact, and highlights manual numpad entry so the player finishes the hand before the timer expires. |
| **Screen capture permission denied** (`NotAllowedError` or unsupported browser) | Rejected `navigator.mediaDevices.getDisplayMedia()` promise | Shows clear inline banner: *"Screen capture permission denied — continue in Manual Mode or retry."* Does not block manual play or LAN companion usage. |
| **Invalid math / CVCX inputs** (e.g., bankroll ≤ 0, penetration outside 50–85%, non-monotonic bet ramp, negative paytable) | Pydantic schema validation on FastAPI + inline React form validation | API returns `422 Unprocessable Entity` with field-specific messages; UI highlights offending input in muted red and preserves the last valid baseline calculation rather than showing `NaN` or crashing. |
| **Python FastAPI service down / unreachable** | WebSocket `onclose` / `onerror` or failed REST fetch | Top bar switches to a high-visibility **DISCONNECTED — Reconnecting...** indicator with exponential backoff (0.5 s → 3 s). Local UI preserves visible counts read-only until reconnected, then automatically re-syncs from the server's latest `shoe_state`. |
| **LAN tablet Wi-Fi drop or expired PIN token** | WebSocket close code `4401` (unauthorized) or network timeout | On network drop, tablet auto-reconnects and pulls full authoritative `shoe_state` snapshot; on `4401`, tablet smoothly returns to the 6-digit PIN unlock screen. |
| **SQLite write lock / disk full** | Caught `sqlite3.OperationalError` in persistence layer | Returns `503` with a plain-language toast (*"Could not save preset/log locally — live tracking unaffected"*). Active shoe math continues uninterrupted in RAM. |

---

## 8. Testing & Verification Plan

| PRD Criterion | Test Type | Verification Method |
| :--- | :--- | :--- |
| **< 300–500 ms Decision Latency** | Automated Benchmark (`pytest` + WebSocket timing harness) | Replay 200 synthetic 1080p JPEG frames over `/ws/vision` and 200 `manual_card` taps over `/ws/session`; assert **p95 end-to-end latency < 300 ms** and **p99 < 500 ms**. Assert `POST /api/math/baseline` completes in **< 50 ms** across all rule toggles. |
| **≥ 98% OCR Accuracy (Evolution & Pragmatic)** | Automated Vision Suite (`pytest`) | Run recorded 1080p test clips (full Evolution and Pragmatic 7-seat shoes with ground-truth rank + Red/Black 7 labels) through the OpenCV + RapidOCR pipeline. Assert **≥ 98% rank & color accuracy**, zero duplicate counts on static frames, and 100% pause-trigger accuracy on injected glare/occlusion clips. |
| **±1–2% CVCX Mathematical Parity** | Automated Math Suite (`pytest` + Numba simulator) | Compare `POST /api/math/baseline` outputs (EV/hr, RoR %, TC frequencies) against stored CVCX reference CSV fixtures across 4/6/8 decks, 50%/65%/75%/85% penetration, S17/H17, DAS/LS/ENHC, and all 6 counting systems (Hi-Lo, Wong Halves, Zen, KO, TKO, Red 7). Verify exact deviation triggers (e.g., 16 vs. 10 at TC 0, Insurance at TC +3) and closed-form side-bet thresholds for default and custom paytables. |
| **Zero Data Leakage & RAM-Only Processing** | Automated Security Audit | Monitor workspace and `/tmp` directories during a 100-frame live `/ws/vision` test to assert zero image files created on disk; run browser DevTools/Playwright network intercept confirming zero external outbound URLs during tracking. |
| **UI, Privacy & LAN Companion Flows** | Automated (`Vitest` + Playwright) & Manual Checklist | Verify Red 7 splits `7` into Red/Black 7; verify Undo and in-place card editing restore exact counts; verify Incognito skips `session_logs` and Wipe empties SQLite immediately; manually verify LAN tablet Chrome/Safari loads with zero horizontal scroll and enforces PIN lock/unlock. |

---

## 9. Project Folder Structure

```text
bj_antigravity/
├── docs/
│   ├── PRD.md
│   └── DESIGN.md
├── backend/
│   ├── pyproject.toml                  # FastAPI, uvicorn, numpy, numba, opencv-python-headless, rapidocr-onnxruntime, rapidfuzz, pytest
│   ├── data/
│   │   ├── app.db                      # Auto-created single-file SQLite database (gitignored)
│   │   ├── math_tables/                # Pre-computed Numba-simulated TC/RC distributions & EV/variance curves (.npz/.json)
│   │   ├── strategy_tables/            # Verified Basic Strategy + system-specific deviation index JSONs (Hi-Lo, Zen, Halves, KO, TKO, Red 7)
│   │   └── card_templates/             # Evolution & Pragmatic normalized card-rank templates
│   ├── app/
│   │   ├── main.py                     # FastAPI entrypoint, CORS/LAN middleware, router registration
│   │   ├── config.py                   # Runtime settings & loopback/LAN token helpers
│   │   ├── db/
│   │   │   ├── database.py             # SQLite connection, schema init, seed defaults, VACUUM wipe
│   │   │   └── repositories.py         # CRUD for presets, spreads, side bets, calibrations, session logs
│   │   ├── math/
│   │   │   ├── counting.py             # Card tags, RC/TC/TKO/IRC calculators for all 6 systems
│   │   │   ├── baseline.py             # Pre-computed table loader + analytical EV/hr, RoR, spread aggregator
│   │   │   ├── strategy.py             # Basic Strategy + Illustrious 18 / Fab 4 / system deviations + ENHC/RSA logic
│   │   │   ├── side_bets.py            # Exact closed-form combinatorics for Insurance, 21+3, Perfect Pairs
│   │   │   └── numba_sim.py            # Offline Numba-JIT Monte Carlo generator & CVCX parity verifier
│   │   ├── vision/
│   │   │   ├── pipeline.py             # RAM-only frame decode, ROI crop, stability filter, confidence gating
│   │   │   ├── card_recognizer.py      # Pluggable recognizer interface + OpenCV multi-scale template & HSV Red/Black 7
│   │   │   └── nickname_ocr.py         # RapidOCR ONNX seat-label reader + rapidfuzz matching
│   │   ├── session/
│   │   │   ├── shoe_manager.py         # Authoritative in-memory shoe state, card event log, Undo/edit, splits
│   │   │   └── ws_hub.py               # /ws/session multi-client broadcast hub & /ws/vision frame handler
│   │   └── api/
│   │       ├── routes_presets.py       # Presets, spreads, side-bet paytables, calibrations REST routes
│   │       ├── routes_shoe.py          # Baseline math, shoe start/end, session history REST routes
│   │       └── routes_auth.py          # LAN PIN configuration, QR payload, token verification
│   └── tests/
│       ├── fixtures/                   # CVCX benchmark CSVs & recorded 1080p Evolution/Pragmatic test clips
│       ├── test_math_cvcx.py
│       ├── test_vision_accuracy.py
│       ├── test_latency_and_ram.py
│       └── test_session_and_auth.py
└── frontend/
    ├── package.json                    # React, TypeScript, Vite, Tailwind CSS, shadcn/ui, lucide-react
    ├── vite.config.ts                  # Binds 0.0.0.0:5173, proxies /api & /ws -> 127.0.0.1:8000
    ├── index.html
    └── src/
        ├── main.tsx
        ├── App.tsx                     # Top stealth nav bar, view routing, responsive desktop vs. companion detection
        ├── types/                      # Shared TypeScript interfaces matching FastAPI JSON schemas
        ├── services/
        │   ├── api.ts                  # Typed REST client with LAN bearer token handling
        │   ├── sessionSocket.ts        # Auto-reconnecting /ws/session client & state sync store
        │   └── visionCapture.ts        # getDisplayMedia, Web Worker ticker, OffscreenCanvas diff & /ws/vision binary sender
        ├── workers/
        │   └── frameTicker.worker.ts   # Unthrottled 4–5 FPS timer for unfocused desktop tabs
        ├── components/
        │   ├── ui/                     # shadcn/ui dark stealth primitives
        │   ├── setup/                  # Rule config, bet ramp editor, side-bet paytable editor, baseline EV preview card
        │   ├── calibration/            # Interactive draggable/resizable ROI overlay on live video preview
        │   ├── live/                   # Count strip, bet/Wong banner, side-bet badges, table boxes, decision card, manual numpad
        │   ├── companion/              # Touch-first mobile/tablet layout & 6-digit PIN unlock screen
        │   └── history/                # Session logs table, Incognito toggle, Wipe confirmation, LAN QR modal
        └── hooks/
            └── useHotkeys.ts           # Keyboard shortcuts (2-A, Z undo, Shift+R new shoe, Space pause OCR)
```

---

## 10. Architectural Decision Log

| # | Decision Area | Options Considered | Chosen Option | Why |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Real-Time Communication** (React ↔ FastAPI) | 1. Persistent WebSocket (`/ws/session`) + REST CRUD<br>2. REST `POST` + SSE<br>3. REST + Short HTTP Polling | **Option 1: Persistent WebSocket (`/ws/session`) + REST for Setup/History** | Lowest local round-trip latency (~1–5 ms), full-duplex for hotkeys and server-pushed OCR alerts, native to FastAPI/browsers, and directly powers LAN companion broadcast. |
| **2** | **Screen Capture Piping** (`getDisplayMedia` → Vision) | 1. Dedicated Binary WS (`/ws/vision`) with Canvas sampling & backpressure<br>2. Local WebRTC (`aiortc`)<br>3. Base64 ROI crops over `/ws/session` or HTTP `POST` | **Option 1: Dedicated Binary WebSocket (`/ws/vision`) with Canvas Sampling + Backpressure** | Avoids heavy native `aiortc`/FFmpeg deps on Linux, prevents frame bytes from blocking `/ws/session`, uses a Web Worker timer to avoid background-tab throttling, skips static frames via pixel diff, and guarantees a strict RAM-only lifecycle. |
| **3** | **Local OCR & Card Recognition Engine** | 1. Hybrid OpenCV Multi-Scale Template Matching + HSV Color (cards) + `RapidOCR` ONNX (nicknames)<br>2. Local ONNX/CNN card classifier + `RapidOCR`<br>3. General OCR (`PaddleOCR`/`Tesseract`) everywhere | **Option 1: Hybrid OpenCV Template Matching + HSV Color (Cards) + `RapidOCR` ONNX (Nicknames Only)** | Runs in ~15–30 ms on CPU with zero GPU or upfront ML training dataset, excels on crisp 1080p Evolution/Pragmatic layouts, yields clean correlation confidence scores for glare pausing, and stays behind a pluggable interface for future ML upgrades. |
| **4** | **LAN Companion Sync & PIN Protection** | 1. Shared Backend Broadcast Room (`/ws/session`, bidirectional) + Optional 6-Digit PIN/QR Token<br>2. Strict Single-Writer Lock + Static `.env` Token<br>3. Independent Per-Device Sessions + HTTP Basic Auth | **Option 1: Shared Backend Broadcast Room (`/ws/session`) + Optional 6-Digit PIN / QR Token** | FastAPI remains the single source of truth with zero state drift across desktop and tablet, enables seamless hybrid OCR + tablet override workflows, and provides frictionless mobile pairing without typing long static tokens. |
| **5** | **EV, RoR & Deviation Math Engine** | 1. Pre-Computed Numba-Simulated Tables + Analytical Aggregator + Closed-Form Side-Bet Combinatorics<br>2. On-Demand Live Numba Monte Carlo per config change<br>3. Textbook Linear Gaussian Approximations | **Option 1: Pre-Computed Numba-Simulated Tables + Instant Analytical Aggregator + Closed-Form Side-Bet Combinatorics** | Mirrors CVCX's own architecture: delivers < 5 ms deterministic updates on rule/spread toggles while maintaining ±1–2% CVCX parity across all 6 systems (including unbalanced KO/Red 7) and supporting arbitrary custom side-bet paytables instantaneously. |

*(PRD-fixed constraints honored throughout: React + TypeScript + Vite + Tailwind + shadcn/ui, Python FastAPI + NumPy/Numba, single-file local SQLite, zero-disk RAM-only video processing, `0.0.0.0` LAN binding, two-command Linux startup, no Docker or cloud services.)*
