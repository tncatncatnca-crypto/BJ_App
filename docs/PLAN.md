# MVP Implementation Plan — Online Blackjack Advantage Play Assistant

**Derived from:** Approved [PRD.md](./PRD.md) and [DESIGN.md](./DESIGN.md)  
**Structure:** 9 thin, end-to-end vertical slices. After every task, both services run cleanly (`uvicorn` on `:8000` and `vite` on `:5173`) and the user can exercise the new capability directly in the browser.

---

## Task 1: Running Skeleton & Dark Stealth Health Page

### 1. Goal
Stand up the minimal two-command local stack (`uvicorn` on `0.0.0.0:8000` and `vite` on `0.0.0.0:5173` proxying `/api` and `/ws` to `127.0.0.1:8000`) and render a single dark, low-contrast page that displays live backend health status (and a clear disconnected state if the backend stops)—nothing else.

### 2. PRD Acceptance Criteria Covered
- **Section 8 Constraints:** React + TypeScript + Vite + Tailwind CSS + shadcn/ui dark stealth frontend; Python FastAPI backend; `0.0.0.0` binding; local-only two-command Linux startup.
- **DESIGN Section 7 Error Handling (Baseline):** High-visibility disconnected/reconnecting indicator when FastAPI is unreachable.

### 3. Exact Files Created / Changed
- **Create:** `backend/pyproject.toml`
- **Create:** `backend/app/config.py`
- **Create:** `backend/app/main.py` (FastAPI app + `GET /api/health` endpoint)
- **Create:** `frontend/package.json`
- **Create:** `frontend/vite.config.ts` (binds `0.0.0.0:5173`, proxies `/api` and `/ws` to `127.0.0.1:8000`)
- **Create:** `frontend/index.html`
- **Create:** `frontend/src/main.tsx`
- **Create:** `frontend/src/App.tsx` (single dark-themed health status page)
- **Create:** `frontend/src/services/api.ts` (typed health check fetch)
- **Create:** `frontend/src/components/ui/` (base dark stealth Tailwind + shadcn/ui theme primitives)

### 4. Manual Test (< 5 Minutes)
1. In terminal 1 (`backend/`): run `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
2. In terminal 2 (`frontend/`): run `npm run dev -- --host 0.0.0.0 --port 5173`.
3. Open `http://localhost:5173` in a desktop browser and confirm a single dark-themed page loads showing **Backend: Connected / Healthy** (via proxied `/api/health`).
4. Stop `uvicorn` (`Ctrl+C`), refresh or wait for the health poll, and confirm the badge switches to **DISCONNECTED**; restart `uvicorn` and confirm it returns to **Healthy**.

---

## Task 2: Multi-System Counting & Manual Box/Numpad Live Tracking

### 1. Goal
Select deck count (4, 6, or 8) and counting system (Hi-Lo, Wong Halves, Zen, KO, TKO, or Red 7), start a live shoe synced over `/ws/session`, mark active seats and "My Box(es)", enter cards via the clickable rank numpad (`2–10`, `J`, `Q`, `K`, `A`, dynamically splitting `7` into **Red 7 (+1)** and **Black 7 (0)** when Red 7 is active) or keyboard hotkeys, Undo (`Z`), click any rendered card to edit/replace it in place, clear the round, or trigger **New Shoe / Reset** (`Shift+R`)—seeing remaining cards, remaining decks, RC, and TC update in real time.

### 2. PRD Acceptance Criteria Covered
- **View 1 AC #1:** Selecting 4, 6, or 8 decks sets starting cards to 208, 312, or 416.
- **View 1 AC #3 (Counting Tags & Mode):** Switching counting systems updates card tag values and True Count vs. Running Count mode (including Initial Running Count for KO/Red 7).
- **View 2 AC #1:** Entering any card decrements remaining cards by 1, updates remaining decks, and updates RC and TC immediately.
- **View 2 AC #2:** Selecting active seats, marking "My Box(es)", targeting Dealer / My Box / Other Seat, clicking or pressing `2–A`, and clicking **Undo** reverts the last card and restores the previous count.
- **View 2 AC #3:** Single `7` button for Hi-Lo/Zen/Wong Halves/KO/TKO; splits into **Red 7 (+1)** and **Black 7 (0)** when Red 7 is active.
- **Guardrail #4:** Mid-hand misclick recovery via **Undo (Z)** or clicking a card badge to replace it in place.
- **Guardrail #5:** **New Shoe / Reset (`Shift+R`)** resets remaining cards to full shoe size and resets RC to `0` (or the system's IRC for KO/Red 7).

### 3. Exact Files Created / Changed
- **Create:** `backend/app/math/counting.py`
- **Create:** `backend/app/session/shoe_manager.py`
- **Create:** `backend/app/session/ws_hub.py` (`/ws/session` broadcast hub)
- **Create:** `backend/app/api/routes_shoe.py` (`POST /api/shoe/start`)
- **Modify:** `backend/app/main.py` (register `routes_shoe` and `/ws/session`)
- **Create:** `frontend/src/types/` (shared `ShoeState`, `CardEvent`, and WS message interfaces)
- **Create:** `frontend/src/services/sessionSocket.ts` (auto-reconnecting `/ws/session` client)
- **Create:** `frontend/src/hooks/useHotkeys.ts` (`2–A`, `Z` undo, `Shift+R` new shoe)
- **Create:** `frontend/src/components/setup/` (deck count & counting system selector + Start Live Shoe button)
- **Create:** `frontend/src/components/live/` (shoe/RC/TC strip, active table boxes, card edit popover, manual numpad with conditional Red/Black 7)
- **Modify:** `frontend/src/services/api.ts` (add `startShoe`)
- **Modify:** `frontend/src/App.tsx` (switch between Setup and Live Dashboard)

### 4. Manual Test (< 5 Minutes)
1. Select **6 Decks** and **Hi-Lo**, click **Start Live Shoe**, and verify **312/312 left (6.00 decks)**, **RC: 0**, **TC: 0.0**.
2. Mark Seat 4 as **My Box**, target **Dealer** and click `10`, target **My Box** and press `10` then `6` on the keyboard; verify **309/312 left**, RC = `-1`, and TC updates immediately.
3. Press `Z` (Undo) and verify the `6` disappears and remaining cards return to `310`; click the `10` in Seat 4 and replace it with `5`, verifying RC/TC recalculate in place.
4. Switch system to **Red 7** on 6 decks, confirm `7` splits into **Red 7 (+1)** and **Black 7 (0)**, enter one of each, and press `Shift+R` to verify full reset to 312 cards and the Red 7 Initial Running Count.

---

## Task 3: Basic Strategy, Count Deviations, Split Hands & ENHC Decisions

### 1. Goal
Add the full classic 7-seat rule toggles (S17/H17, DAS, Late Surrender, 3:2 vs. 6:5, US Peek vs. ENHC, RSA & max split hands 2–4) to Pre-Shoe Setup, and display the live **Turn Decision** panel on the Live Dashboard showing **Basic Strategy**, any active **Index Deviation** (Illustrious 18, Fab 4, and system equivalents across all 6 systems), and the highlighted **Final Decision**, with sequential split-hand tracking and ENHC exposure suppression.

### 2. PRD Acceptance Criteria Covered
- **View 2 AC #5:** When My Box has 2+ cards and Dealer has an upcard, displays Basic Strategy, active index rule, and highlighted **Final Decision** (e.g., 16 vs. 10 under Hi-Lo without surrender: Basic Strategy = Hit; at TC +1 -> Deviation = Stand at TC >= 0, Final Decision = **Stand**; at TC -3 -> Final Decision = **Hit**).
- **Guardrail #7:** Tracks split hands sequentially (`Hand 1/2`, `Hand 2/2`) up to `max_split_hands`, enforces single-card split Aces (unless RSA allows resplitting), and suppresses `-EV` doubles/splits against dealer 10/Ace under ENHC.

### 3. Exact Files Created / Changed
- **Create:** `backend/data/strategy_tables/` (verified Basic Strategy + Illustrious 18 / Fab 4 / system-specific deviation index JSONs for Hi-Lo, Wong Halves, Zen, KO, TKO, Red 7)
- **Create:** `backend/app/math/strategy.py`
- **Modify:** `backend/app/session/shoe_manager.py` (rule config storage, split-hand management via `add_split_hand`, live `decision` evaluation)
- **Modify:** `backend/app/api/routes_shoe.py` (accept full classic rule payload in `POST /api/shoe/start`)
- **Modify:** `frontend/src/types/` (add `RuleConfig`, `DecisionOutput`, and split-hand fields)
- **Modify:** `frontend/src/components/setup/` (add S17/H17, DAS, Late Surrender, 3:2/6:5, US Peek/ENHC, RSA & max split hands controls)
- **Modify:** `frontend/src/components/live/` (add Turn Decision panel + `[+ Add Split]` button and active sub-hand highlight)

### 4. Manual Test (< 5 Minutes)
1. Start a **6D, S17, No Late Surrender, US Peek, Hi-Lo** shoe. Deal Dealer `10` and My Box `10`, `6`.
2. Enter low cards on another seat until **TC >= +1**; confirm Turn Decision shows **Basic Strategy: HIT**, **Active Index: Stand at TC >= 0 (Illustrious 18)**, and **Final Decision: STAND**.
3. Enter high cards until **TC <= -3**; confirm **Final Decision** switches back to **HIT**.
4. Deal `8`, `8` vs. Dealer `10` under **US Peek** (confirm **SPLIT**), click **+ Add Split**, and confirm `Hand 1/2` and `Hand 2/2` highlight sequentially; repeat with **ENHC** enabled and confirm aggressive splits/doubles vs. 10/Ace are suppressed.

---

## Task 4: Pre-Shoe Baseline EV/hr, RoR, Live Bet Sizing & Wong-Out / Floor Guardrails

### 1. Goal
Add the pre-computed Numba math tables and instant analytical aggregator (`POST /api/math/baseline`) so Pre-Shoe Setup shows live Base House Edge, EV/hr, Risk of Ruin (%), Average Bet, and Play Rate (< 500 ms) as rules, penetration (50%–85%), bankroll, unit size, hands/hr, bet ramp (TC or RC mode), and negative-count behavior change; wire live player edge %, optimal bet units, remaining shoe EV, and **Wong Out** vs. **1-Unit Minimum Floor** banners into the Live Dashboard.

### 2. PRD Acceptance Criteria Covered
- **View 1 AC #2:** Toggling any rule (e.g., S17 to H17, 3:2 to 6:5, or penetration 80% to 65%) recalculates and displays pre-shoe baseline EV/hr and RoR within 500 ms.
- **View 1 AC #3 (Bet Spread Mode):** Switching between True Count systems (Hi-Lo, Wong Halves, Zen, TKO) and Running Count systems (KO, Red 7) switches bet-spread inputs accordingly.
- **Guardrail #6:** When count drops at or below `wong_out_threshold`, **Wong Out** mode flashes **SIT OUT / LEAVE TABLE**, while **1-Unit Minimum Floor** locks recommended wager strictly at `1` unit (never `0` or negative).
- **DESIGN Section 7 Error Handling:** Pydantic `422` validation and inline React highlighting for invalid bankroll, penetration, or non-monotonic bet ramps without `NaN` crashes.

### 3. Exact Files Created / Changed
- **Create:** `backend/app/math/numba_sim.py` (offline Numba-JIT table generator for TC/RC distributions and EV/variance curves)
- **Create:** `backend/data/math_tables/` (pre-computed `.npz`/`.json` baseline math tables)
- **Create:** `backend/app/math/baseline.py`
- **Modify:** `backend/app/api/routes_shoe.py` (add `POST /api/math/baseline` with Pydantic validation)
- **Modify:** `backend/app/session/shoe_manager.py` (compute `live_edge_pct`, `recommended_units`, `recommended_bet`, `wong_action`, `remaining_shoe_ev`)
- **Modify:** `frontend/src/types/` (baseline request/response & live bet sizing types)
- **Modify:** `frontend/src/services/api.ts` (add `fetchBaselineMath`)
- **Modify:** `frontend/src/components/setup/` (penetration slider, bankroll/unit/hands-per-hr, TC/RC bet ramp editor, Wong-Out toggle, Baseline Math Preview card)
- **Modify:** `frontend/src/components/live/` (live Edge %, `BET NOW` units/dollars, Remaining Shoe EV, and flashing **SIT OUT / LEAVE TABLE** vs. **1-Unit Floor** banner)

### 4. Manual Test (< 5 Minutes)
1. On Pre-Shoe Setup, toggle **S17 -> H17**, **3:2 -> 6:5**, and penetration **80% -> 65%**; confirm Baseline EV/hr and RoR (%) update within ~50 ms (well under 500 ms) and reflect the worse game.
2. Switch **Hi-Lo -> KO** and confirm the bet-spread inputs switch from True Count to Running Count labels.
3. Enter an invalid bankroll (`0` or `-100`) and confirm inline red validation appears while the last valid baseline stays visible (no `NaN`).
4. Start a shoe with **Wong Out <= -2**, enter high cards to drop TC to `-2.5`, and confirm **SIT OUT / LEAVE TABLE** flashes; restart with **1-Unit Minimum Floor** and confirm the bet locks at **1 Unit** (never 0).

---

## Task 5: Countable Side Bets (Insurance, 21+3, Perfect Pairs) & Custom Paytables

### 1. Goal
Compute exact closed-form combinatorial EV for **Insurance**, **21+3**, and **Perfect Pairs** from live remaining-card composition, ship standard Evolution and Pragmatic Play default paytables (`25:1 / 12:1 / 6:1` and `100:1 / 40:1 / 30:1 / 10:1 / 5:1`) with custom payout overrides in Setup, and display live `PASS` / `+EV BET` badges on the Live Dashboard.

### 2. PRD Acceptance Criteria Covered
- **View 1 AC #4:** Loads standard Evolution / Pragmatic Play default paytables and allows custom payout overrides that immediately adjust the positive-EV threshold.
- **View 2 AC #6:** When the live count/composition crosses the positive-EV threshold for Insurance, 21+3, or Perfect Pairs, the corresponding badge switches from **PASS** to **+EV BET**.

### 3. Exact Files Created / Changed
- **Create:** `backend/app/math/side_bets.py`
- **Modify:** `backend/app/session/shoe_manager.py` (track remaining rank counts & evaluate `side_bets` on every state change)
- **Modify:** `backend/app/api/routes_shoe.py` (accept active side-bet paytable config in `POST /api/shoe/start`)
- **Modify:** `frontend/src/types/` (side-bet paytable & live EV status types)
- **Modify:** `frontend/src/components/setup/` (Side-Bet Paytables card with Evolution/Pragmatic defaults and custom multiplier inputs)
- **Modify:** `frontend/src/components/live/` (Side-Bet badges strip for Insurance, 21+3, Perfect Pairs)

### 4. Manual Test (< 5 Minutes)
1. On Pre-Shoe Setup, verify default **Evolution / Pragmatic** paytables load as `25 / 12 / 6 :1` (Perfect Pairs) and `100 / 40 / 30 / 10 / 5 :1` (21+3).
2. Start a 6D Hi-Lo shoe and verify all three side-bet badges start at **PASS**.
3. Enter low cards (`2–6`) until **TC >= +3** and confirm **Insurance** flips to **+EV BET**.
4. Return to Setup, raise the Perfect Pairs custom payout multipliers, restart a shoe, and confirm Perfect Pairs triggers **+EV BET** at a lower count threshold.

---

## Task 6: Local SQLite Persistence — Presets, Session History, Incognito & Wipe

### 1. Goal
Persist rule presets, bet spread profiles, side-bet paytables, and completed shoe summaries in a single local SQLite file (`backend/data/app.db`) initialized and seeded automatically on startup; add Preset Save/Save As/Delete controls to Setup and build the **Session History & Privacy** view with **No-Log / Incognito** mode and **Wipe All History** (with optional preset wipe + SQLite `VACUUM`).

### 2. PRD Acceptance Criteria Covered
- **View 1 AC #5:** Saving a preset writes locally, and reloading the page restores all saved rule presets, side-bet paytables, and bet spreads.
- **View 3 AC #1:** Ending a session (with Incognito off) logs one summary row with date, ruleset, counting system, hands played, theoretical EV, and user-entered net win/loss.
- **View 3 AC #2:** Enabling **No-Log / Incognito** before or during a session prevents any session data from being saved when the shoe ends or browser closes.
- **View 3 AC #3:** Clicking **Wipe All History** permanently deletes all logged sessions (and optionally presets) and empties the history table immediately.

### 3. Exact Files Created / Changed
- **Create:** `backend/app/db/database.py` (SQLite schema init, default preset/paytable seeding, `VACUUM` wipe)
- **Create:** `backend/app/db/repositories.py` (CRUD for `rule_presets`, `bet_spread_profiles`, `side_bet_paytables`, `roi_calibrations`, `session_logs`, `app_settings`)
- **Create:** `backend/app/api/routes_presets.py` (`GET/POST/PUT/DELETE` for `/api/presets/rules`, `/api/presets/spreads`, `/api/presets/side-bets`, `/api/presets/calibrations`)
- **Modify:** `backend/app/api/routes_shoe.py` (add `POST /api/shoe/end`, `GET /api/sessions`, `DELETE /api/sessions?include_presets=...`)
- **Modify:** `backend/app/main.py` (initialize SQLite DB on startup, register `routes_presets`)
- **Create:** `backend/tests/test_session_and_auth.py` (persistence, Incognito no-log, and Wipe/VACUUM tests)
- **Create:** `frontend/src/components/history/` (Session History table, aggregate totals, Incognito toggle, Wipe All History confirmation modal)
- **Modify:** `frontend/src/components/setup/` (Preset bar: selector, Save, Save As, Delete)
- **Modify:** `frontend/src/components/live/` (End Shoe dialog for user-entered actual net PnL + notes)
- **Modify:** `frontend/src/services/api.ts` (preset CRUD + session history/end/wipe calls)
- **Modify:** `frontend/src/App.tsx` (top nav bar for Setup / Live / History + always-visible Incognito badge)

### 4. Manual Test (< 5 Minutes)
1. On Setup, customize rules, bet spread, and side-bet paytables, click **Save As** (e.g., `"My 6D Table"`), hard-reload the browser (`Ctrl+Shift+R`), and confirm the preset and all its settings reload from SQLite.
2. Start a shoe with **Incognito: OFF**, enter a few cards, click **End Shoe**, enter `+$125`, and open **History** to verify one summary row appears.
3. Toggle **Incognito: ON**, start and end another shoe, and confirm no new row is added to History.
4. Click **Wipe All History**, confirm the dialog, and verify the table empties immediately (and stays empty after a reload).

---

## Task 7: Responsive LAN Mobile/Tablet Companion & Optional 6-Digit PIN / QR Gate

### 1. Goal
Enable a phone or tablet on the same local Wi-Fi (`http://<linux-lan-ip>:5173`) to open a touch-first, zero-horizontal-scroll **Manual Companion View** synced live with the desktop over `/ws/session`, protected by an optional 6-digit PIN / QR pairing gate (with automatic loopback bypass for the desktop browser and 5-attempt/min brute-force rate limiting) plus a desktop **Read-Only Companion** toggle.

### 2. PRD Acceptance Criteria Covered
- **View 2 AC #7:** Opening the local LAN URL (with optional PIN/token if enabled) on a mobile/tablet browser on the same Wi-Fi displays counts, bet recommendation, seat boxes, decision banner, and touch card pad cleanly without horizontal scrolling.
- **Guardrail #9 (DESIGN Section 5):** Desktop top bar displays connected companion count and provides a 1-click **Read-Only Companion** toggle.
- **DESIGN Section 6 Security:** Loopback requests bypass PIN via Vite peer-socket secret header; LAN clients authenticate via `POST /api/auth/verify-pin` and receive an HMAC bearer token; unauthorized/expired WS connections close with `4401` and return to the PIN screen.

### 3. Exact Files Created / Changed
- **Modify:** `backend/app/config.py` (loopback secret verification & in-memory HMAC bearer token helpers)
- **Create:** `backend/app/api/routes_auth.py` (`POST /api/auth/pin-config`, `POST /api/auth/verify-pin` with 5/min rate limiter, LAN IP/QR payload)
- **Modify:** `backend/app/session/ws_hub.py` (LAN token validation on `/ws/session`, `4401` close code, `connected_companions` counter, `companion_read_only` enforcement)
- **Modify:** `backend/app/main.py` (register `routes_auth` and LAN auth dependency)
- **Modify:** `backend/tests/test_session_and_auth.py` (add PIN auth, rate-limit, loopback bypass, and `4401` WS tests)
- **Modify:** `frontend/vite.config.ts` (inject per-process loopback secret header only when real TCP peer socket is `127.0.0.1`/`::1`)
- **Create:** `frontend/src/components/companion/` (touch-first mobile/tablet Manual Companion view + 6-digit PIN unlock keypad)
- **Modify:** `frontend/src/components/history/` (LAN Companion Settings bar: LAN URL, PIN enable/rotate toggle, QR code modal)
- **Modify:** `frontend/src/services/api.ts` (attach LAN bearer token)
- **Modify:** `frontend/src/services/sessionSocket.ts` (pass `?token=`, handle `4401` redirect to PIN keypad)
- **Modify:** `frontend/src/App.tsx` (responsive mobile/tablet companion layout detection + desktop companion count & Read-Only toggle)

### 4. Manual Test (< 5 Minutes)
1. On desktop **History**, enable **LAN PIN Protection** and click **Show QR** to view the LAN URL and 6-digit PIN.
2. Open the LAN URL on a phone/tablet on the same Wi-Fi (or a mobile-sized browser window via LAN IP) and confirm the 6-digit PIN screen blocks access until the correct PIN is entered.
3. Once unlocked, verify counts, bet recommendation, seat boxes, decision banner, and the touch card pad fit with **zero horizontal scrolling**.
4. Tap a card on the tablet and confirm the desktop updates immediately; toggle **Read-Only Companion** on desktop and confirm tablet taps are ignored while live updates continue mirroring.

---

## Task 8: Screen Capture, Studio Presets, ROI Calibration Overlay & Live RAM-Only OCR

### 1. Goal
Wire desktop `getDisplayMedia` screen capture (Web Worker 4–5 FPS ticker, `OffscreenCanvas` ROI motion diff, 1-in-flight backpressure over binary `/ws/vision`), ship Evolution and Pragmatic Play 1080p default ROI presets with a fullscreen draggable/resizable **ROI Calibration Overlay** (including a small **"Grab Card Template from ROI"** helper so real card ranks can be captured/refreshed directly from a live stream alongside the baseline templates), and run RAM-only OpenCV multi-scale template matching + HSV Red/Black 7 recognition and `RapidOCR` + `rapidfuzz` nickname-to-seat mapping—complete with duplicate-frame suppression, glare/occlusion auto-pause, missing-nickname fallback, and dropped-stream recovery.

### 2. PRD Acceptance Criteria Covered
- **View 2 AC #4:** Selecting Evolution or Pragmatic Play preset (or dragging bounding boxes in calibration overlay for Dealer / My Seat / Other Seats) locates the configured nickname on a 1080p 7-seat table, maps cards to My Box(es) (including splits) and Dealer upcard, and counts all other seats without duplicate reads.
- **Guardrail #1:** Low-confidence glare/occlusion (`< 0.82`) plays subtle visual/audio alert, pauses auto-counting, highlights the uncertain seat in amber, and prompts manual entry + **Resume OCR**.
- **Guardrail #2:** Unmatched nickname (`< 75%` fuzzy match) displays *"Nickname not detected — counting table cards only"* and lets the user click **Mark My Box**.
- **Guardrail #3:** Dropped/minimized screen stream (`MediaStreamTrack.onended`) preserves exact RC/TC/remaining cards and switches seamlessly into Manual Mode.
- **Guardrail #8 (DESIGN Section 5):** 2–3 consecutive identical frame stability filter prevents duplicate reads on static frames or dealing animations.
- **Section 8 Privacy Constraint:** Raw frames processed strictly in RAM and discarded immediately; zero disk writes.

### 3. Exact Files Created / Changed
- **Create:** `backend/data/card_templates/` (normalized Evolution & Pragmatic card-rank templates)
- **Create:** `backend/app/vision/card_recognizer.py` (pluggable recognizer interface + OpenCV multi-scale template matcher + HSV Red/Black 7 classifier)
- **Create:** `backend/app/vision/nickname_ocr.py` (`RapidOCR` ONNX seat-label reader + `rapidfuzz` matching)
- **Create:** `backend/app/vision/pipeline.py` (RAM-only `np.frombuffer`/`cv2.imdecode`, ROI crop, 2–3 frame stability tracker, confidence gating)
- **Modify:** `backend/app/session/ws_hub.py` (add `/ws/vision` binary WebSocket handler feeding confirmed cards into `shoe_manager` and emitting `ocr_alert`)
- **Modify:** `backend/app/db/database.py` (seed default Evolution & Pragmatic 1080p `roi_calibrations`)
- **Create:** `frontend/src/workers/frameTicker.worker.ts` (unthrottled 4–5 FPS timer)
- **Create:** `frontend/src/services/visionCapture.ts` (`getDisplayMedia`, `OffscreenCanvas` diff, 1-in-flight `/ws/vision` sender, `onended` handler)
- **Create:** `frontend/src/components/calibration/` (fullscreen interactive ROI Calibration Overlay with draggable/resizable Dealer + 7 Seat boxes, **"Grab Card Template from ROI"** helper, and live OCR latency/nickname readout)
- **Modify:** `frontend/src/components/live/` (OCR status/latency badge, Pause/Resume OCR button, amber uncertain-seat highlight + audio chime, missing-nickname banner, dropped-stream toast)
- **Modify:** `frontend/src/components/setup/` (wire **Calibrate Screen ROIs...** button and player nickname input)

### 4. Manual Test (< 5 Minutes)
1. Open a 1080p Evolution or Pragmatic blackjack table screenshot/video in another browser tab; on Setup, click **Calibrate Screen ROIs...**, share that tab, select the studio preset, adjust a box if needed, verify the live nickname match & ms/frame readout, and click **Save & OK**.
2. Start a Live Shoe with OCR active and confirm dealt cards populate the boxes once (no duplicate counts on static frames) and update RC/TC/Final Decision automatically.
3. Trigger a glare/obscured card (or lower confidence test) and verify OCR pauses with an amber seat highlight and alert; manually enter the card and click **Resume OCR**.
4. Click **Stop Sharing** in the browser bar and confirm the dashboard switches to **Manual Mode** while keeping exact RC, TC, and remaining cards intact.

---

## Task 8.1: Vision Auto-Calibration, Card Segmentation & Nickname OCR Upgrade

Zero-draw **Auto-Detect Table & Seats** (button + pre-scan on share start unless a calibration is locked), white-card segmentation with top-left rank-corner hybrid template/RapidOCR scoring, per-seat multiset hand-state tracking (no double counts, clean reset on empty felt), and high-contrast nickname OCR. See DESIGN "Task 8.1" subsection. Verified by `backend/tests/test_vision_autodetect.py` plus the existing vision suites and frontend source tests.

---

## Task 8.2: Robust Card Reading (Zero-Read Fix), Suits, Per-Seat Consensus, Adaptive Zones & PiP Debug Preview

Executed as sequential sub-steps, with `pytest` + `npm test` green after each one (see DESIGN "Task 8.2" subsection):
1. **Zero-read root cause:** HUD-first viewport detection with a wider felt hue range, fresh vision state on every `/ws/vision` connect, aspect-preserving capture downscale, table-wide card-blob discovery assigned to zones.
2. **Suits + glare preprocessing:** rank + suit (♠♥♦♣) + colour on every card (`suit` stored on card events and displayed), and a CLAHE/glare-inpaint second pass for low-confidence cards.
3. **Per-seat consensus & non-blocking fallback:** 5-frame voting, uncertain seats held individually, a `SEAT_UNCERTAIN` alert after ≥ 2 s, and no automatic table-wide pause.
4. **Adaptive zones & secondary HUD cross-validation:** Evolution curved-felt default geometry (`DEALER` upper-center felt, `S1–S7` lower betting arc inset from discard tray/shoe), top-right `Dealer's Hand` / `Your Hand` HUD as secondary cross-validator only, per-seat ROI diff caching (< 150 ms/frame), and resize-triggered viewport re-detection.
5. **PiP debug preview & inline ROI editor:** `frame_ack.debug` metadata plus the resizable `VisionPreviewPip.tsx` overlay with non-overlapping per-seat suit/rank labels and inline drag/resize ROI editing + save.

- **Modify:** `backend/app/vision/{table_detector,card_recognizer,pipeline}.py`, `backend/app/session/{ws_hub,shoe_manager}.py`, `backend/app/main.py`, `frontend/src/services/visionCapture.ts`, `frontend/src/components/live/*`
- **Create:** `backend/tests/test_vision_robust.py`, `frontend/src/components/live/VisionPreviewPip.tsx`
- **Manual test:** share the table tab and open the PiP preview. Confirm the table and zone boxes line up and every dealt card shows e.g. `Seat 4: K♠ [92%]`. Resize the window and confirm the boxes follow. Cover a card briefly and confirm only that seat turns amber, with a prompt after about 2 s while the other seats keep counting.

---

## Task 9: CVCX Parity, OCR Accuracy, Latency & Zero-Leakage Verification Suite

### 1. Goal
Build and run the automated verification suites proving all four PRD Section 9 success criteria—±1–2% CVCX mathematical parity across all 6 counting systems and rule combinations, ≥ 98% OCR rank & Red/Black 7 accuracy on recorded 1080p Evolution/Pragmatic fixtures, < 300–500 ms end-to-end decision latency, and zero disk writes / zero outbound network calls—and apply any final table/threshold calibrations needed for a clean green run.

### 2. PRD Acceptance Criteria Covered
- **Section 9 Success Criterion #1 (Decision Latency):** End-to-end card-to-decision latency p95 < 300 ms and p99 < 500 ms (and `POST /api/math/baseline` < 50 ms).
- **Section 9 Success Criterion #2 (OCR Accuracy):** ≥ 98% card rank and Red/Black 7 recognition accuracy across full Evolution & Pragmatic 1080p test fixtures, zero duplicate counts on static frames, and 100% glare-pause trigger accuracy.
- **Section 9 Success Criterion #3 (Mathematical Accuracy):** Baseline EV/hr, RoR (%), and TC distribution within ±1–2% of CVCX benchmark fixtures across 4/6/8 decks, 50%–85% penetration, S17/H17, DAS/LS/ENHC, and all 6 systems.
- **Section 9 Success Criterion #4 (Zero Data Leakage):** Zero image/frame files written to workspace or `/tmp` during live `/ws/vision` tracking and zero external outbound network requests.

### 3. Exact Files Created / Changed
- **Create:** `backend/tests/fixtures/` (self-contained, generated CVCX reference CSV benchmarks & synthetic 1080p Evolution/Pragmatic card test frames with ground-truth rank & Red/Black 7 labels so `pytest -v` runs out of the box with zero external dependencies)
- **Create:** `backend/tests/test_math_cvcx.py`
- **Create:** `backend/tests/test_vision_accuracy.py`
- **Create:** `backend/tests/test_latency_and_ram.py`
- **Modify:** `backend/app/math/numba_sim.py` (add CVCX fixture parity checker)
- **Modify (as needed from benchmark results):** `backend/data/math_tables/` or `backend/app/vision/card_recognizer.py` (calibration tuning only if any assertion misses tolerance)

### 4. Manual Test (< 5 Minutes)
1. In `backend/`, run `pytest -v` and confirm all four suites (`test_math_cvcx.py`, `test_vision_accuracy.py`, `test_latency_and_ram.py`, `test_session_and_auth.py`) pass with printed metrics showing CVCX parity ≤ ±2%, OCR accuracy ≥ 98%, p95 latency < 300 ms, and 0 files written to disk.
2. Open the Live Dashboard in Chrome/Firefox with DevTools **Network** tab open during an active screen-capture shoe and confirm **zero external/third-party requests** are made.

---

## Explicitly Out of Scope (Excluded from MVP)

Per [PRD.md Section 5](./PRD.md), the following items are intentionally excluded from this plan:

- **Simultaneous multi-table tracking** or synchronized multi-window shoe management.
- **Non-classic blackjack variants:** Infinite / One-to-Many, Free Bet, Lightning, Speed, Switch, Spanish 21, and Double Exposure.
- **Automated mouse clicking / auto-betting execution** (zero bot interaction with casino clients).
- **Cloud accounts, remote user authentication, or cloud sync** (100% local Linux execution + optional local LAN companion only).
- **Beginner tutorials, basic strategy drills, or card-counting training games.**
- **Live per-hand brute-force combinatorial simulation** for turn decisions (v1 uses pre-verified Basic Strategy and index deviation tables for instant latency).
- **Docker containerization or external database servers** (two-command local Linux startup + single-file SQLite only).
