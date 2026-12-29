# Product Requirements Document — Online Blackjack Advantage Play Assistant

## 1. Problem and Goal

Experienced advantage players counting cards in fast-paced online live-dealer blackjack currently juggle mental arithmetic, spreadsheets, and scattered tabs to track running counts, true counts, remaining decks, bet sizing, and index deviations under strict 7-to-15-second decision timers. Any human error—such as misjudging shallow deck penetration, missing an index play, or over-betting relative to bankroll risk—erases the player's thin mathematical edge and raises the risk of ruin. **The goal of this web application** is to automate card tracking and advantage-play math in a single low-latency, local-only workspace that captures table cards via screen vision (or instant manual input) and outputs real-time counts, expected value (EV), risk of ruin (RoR), bet sizing, side-bet edges, and count-adjusted playing decisions on every hand.

---

## 2. Users

All target users are **experienced solo advantage players** playing classic 7-seat online live-dealer shoes (no beginners or casual gamblers):

1. **The Desktop OCR Multi-Box Grinder:** Plays 1–3 seats simultaneously on 1080p Evolution or Pragmatic Play tables. Needs hands-free card and nickname detection so they can focus on placing bets and executing deviations before the shot clock expires.
2. **The System & Side-Bet Optimizer:** Experiments across balanced and unbalanced counting systems (Hi-Lo, Wong Halves, Zen, KO, Red 7), table rules, penetrations, and countable side bets (21+3, Perfect Pairs) to find the highest-EV live tables.
3. **The Manual Hotkey / Tablet Companion Grinder:** Prefers tactile manual entry via desktop keyboard hotkeys or a responsive tablet beside their monitor when playing on setups where screen sharing is impractical or streams are visually noisy.

---

## 3. User Stories

- **As a solo grinder,** I want to configure exact table rules, deck count, penetration, counting system, bankroll, and bet spread before a shoe starts, **so that** baseline EV/hr, RoR, and strategy tables match my exact live table.
- **As a desktop OCR player,** I want the app to locate my table nickname via screen capture and track my seat(s), splits, the dealer's upcard, and other seats automatically, **so that** I receive my exact hand decision without clicking cards mid-round.
- **As a manual or hybrid player,** I want a clickable seat layout and numpad (`2–A`) with hotkeys and Undo, **so that** I can track cards on a tablet or instantly override an OCR misread without losing the count.
- **As an advantage player,** I want to see both Basic Strategy and any active count deviation clearly highlighted on my turn, **so that** I never miss profitable index plays under timer pressure.
- **As a bankroll-conscious grinder,** I want to see pre-shoe EV/hr and RoR alongside live hand edge, optimal bet units, negative-count sit-out prompts, and side-bet edges, **so that** I size every bet accurately.
- **As a privacy-sensitive user,** I want all screen analysis kept strictly in local memory with an Incognito mode and one-click history wipe, **so that** no screenshots or sensitive play logs ever leave my control.

---

## 4. Scope of the First Version (MVP)

- **Pre-Shoe Setup & Rule Presets:** Deck count (4, 6, 8), cut-card penetration (50%–85%), full classic 7-seat rules (H17/S17, DAS, Late Surrender, 3:2 vs. 6:5, US Peek vs. ENHC, RSA and max split hands), bankroll, hands/hour, custom bet spread, negative-count mode ("Wong Out / Sit Out" threshold vs. 1-unit minimum floor), and player table nickname.
- **Multi-System Counting:** Balanced systems (Hi-Lo, Wong Halves, Zen Count) and unbalanced systems (KO with Running Count or True-Counted TKO mode, plus Red 7).
- **Dual EV & RoR Engine:** Pre-shoe baseline EV/hr and RoR (%) plus live per-hand metrics (current player edge, optimal bet unit, and remaining shoe EV).
- **Decision, Deviation & Side-Bet Engine:** Instant Basic Strategy + system-specific index deviations (Illustrious 18, Fab 4, and system equivalents) plus countable side-bet alerts (Insurance, 21+3, Perfect Pairs) shipping with standard Evolution / Pragmatic Play default paytables and custom paytable overrides.
- **Studio Calibration & Dual-Mode Tracking:** Default region presets for Evolution and Pragmatic Play 7-seat layouts with a one-time visual bounding-box calibration overlay (Dealer / My Seat / Other Seats), paired with local OCR seat/nickname mapping and a manual seat/box builder + rank numpad (`2–10`, `J`, `Q`, `K`, `A`, dynamically splitting `7` into Red/Black 7 when Red 7 is active).
- **Responsive Stealth UI, LAN Companion & Local Persistence:** Dark, low-contrast desktop layout with full keyboard hotkeys, LAN-accessible (`0.0.0.0` with optional PIN/token) responsive mobile/tablet companion layout for manual mode, and local presets/session summaries with Incognito and history-wipe controls.

---

## 5. Out of Scope for the MVP

- **Simultaneous multi-table tracking** or synchronized multi-window shoe management.
- **Blackjack variants:** Infinite / One-to-Many, Free Bet, Lightning, Speed, Switch, Spanish 21, or Double Exposure.
- **Automated mouse clicking / auto-betting execution** (no bot interaction with the casino client).
- **Cloud accounts, user authentication, or remote sync.**
- **Beginner tutorials, basic strategy drills, or card-counting training games.**
- **Slow per-hand brute-force combinatorial simulation** for live turn decisions (v1 uses pre-verified index tables for instant speed).

---

## 6. Requirements per Page / View

### View 1: Pre-Shoe Configuration & Presets
Configure rules, counting system, bankroll, bet ramp, side-bet paytables, and player nickname before entering a shoe, with saved local presets and an instant baseline math preview.
- **Acceptance Criteria:**
  1. Selecting 4, 6, or 8 decks sets starting cards to 208, 312, or 416 respectively.
  2. Toggling any rule (e.g., S17 to H17, 3:2 to 6:5, or penetration from 80% to 65%) recalculates and displays pre-shoe baseline EV/hr and RoR within 500 ms.
  3. Switching counting systems updates card tag values and switches bet-spread inputs between True Count (Hi-Lo, Wong Halves, Zen, TKO) and Running Count (standard KO, Red 7).
  4. Side-bet configuration loads standard Evolution / Pragmatic Play default paytables (Perfect Pairs: `25:1 / 12:1 / 6:1`; 21+3: `100:1 / 40:1 / 30:1 / 10:1 / 5:1`) and allows custom payout overrides that adjust the positive-EV count threshold.
  5. Saving a preset writes it locally, and reloading the page restores all saved rule presets, side-bet paytables, and bet spreads.

### View 2: Live Table & Decision Dashboard (Desktop & Mobile/Tablet)
Single-screen dark operational view showing shoe progress, live counts, EV/bet sizing, table boxes, card pad, side-bet status, and turn decisions.
- **Acceptance Criteria:**
  1. **Card & Deck Countdown:** Entering or detecting any card decrements remaining cards by 1 (e.g., 312 to 311), updates remaining decks, and updates RC and TC immediately.
  2. **Manual Box & Numpad Input:** Selecting active table seats, marking "My Box(es)," clicking a target box (Dealer, My Box, or Other Seat), and clicking/pressing `2–A` visually builds that hand and updates counts; clicking **Undo** reverts the last card and restores the previous count.
  3. **Conditional Color Input:** Under Hi-Lo, Zen, Wong Halves, or KO, only a single `7` button appears; selecting Red 7 replaces `7` with **Red 7** (+1) and **Black 7** (0).
  4. **Screen Capture, Studio Presets & Calibration (Desktop):** Selecting the Evolution or Pragmatic Play layout preset (or dragging bounding boxes in the calibration overlay for Dealer / My Seat / Other Seats) locates the configured nickname on a 1080p 7-seat table, maps cards dealt to "My Box(es)" (including splits) and the dealer upcard, and counts all other seats' cards without duplicate reads. **Zero-draw auto-calibration (Task 8.1):** an **Auto-Detect Table & Seats** action (and an automatic pre-scan when screen sharing starts, unless a manually fine-tuned preset is locked) finds the game viewport inside the shared tab/screen (ignoring browser sidebars, letterbox bars and window offsets), maps the dealer hand, 7 seat card zones and 7 nickname plates relative to it, and reports occupied seats and the user's on-screen nickname; manual dragging remains an optional fine-tune override. **Task 8.2:** every recognized card reports **rank, suit (♠ ♥ ♦ ♣) and colour** with a confidence score (e.g. `Seat 4: K♠ [92%]`); card zones adapt automatically when the shared window is resized/moved (viewport re-detection + per-seat card-blob zone snapping); and a toggleable **Live PiP Debug Preview** draws the local capture feed with the detected table area, dealer/seat zones, card labels/confidences and yellow (glare) / red (occlusion or uncertain seat) highlights — rendered entirely in the browser from metadata only (no frames leave RAM or are returned by the server).
  5. **Decision & Deviation Output:** When My Box has 2+ cards and the Dealer has an upcard, the panel shows Basic Strategy, any active index rule, and a highlighted **Final Decision** (e.g., on 16 vs. 10 under Hi-Lo with no surrender: Basic Strategy = Hit; at TC +1, Deviation = Stand at TC >= 0, Final Decision = **Stand**; at TC -3, Final Decision = **Hit**).
  6. **Side-Bet Alerts:** When the count crosses the positive-EV threshold for Insurance, 21+3, or Perfect Pairs (under the active default or custom paytable), the corresponding side-bet badge switches from "Pass" to "+EV Bet."
  7. **Responsive LAN Companion:** Opening the local LAN URL (with optional PIN/token if enabled) on a mobile/tablet browser on the same Wi-Fi displays counts, bet recommendation, seat boxes, decision banner, and touch card pad cleanly without horizontal scrolling.

### View 3: Session History & Privacy Controls
Review completed shoe/session summaries and manage local data retention.
- **Acceptance Criteria:**
  1. Ending a session (with Incognito off) logs one summary row containing date, ruleset, counting system, hands played, theoretical EV, and user-entered net win/loss.
  2. Enabling **No-Log / Incognito** before or during a session prevents any session data from being saved when the shoe or browser closes.
  3. Clicking **Wipe All History** permanently deletes all logged sessions (and optionally presets) and empties the history table immediately.

---

## 7. Guardrails and Edge Cases

1. **OCR Low Confidence / Card Glare / Occlusion:** Fires when a dealer's hand blocks a card or stream compression blurs a rank below the confidence threshold. *Behavior (Task 8.2 — per-seat, non-blocking):* a low-confidence card is **never counted silently**; only the affected seat is held (highlighted amber in the UI and in the PiP preview) while the dealer and all other seats keep auto-counting. Momentary glare/occlusion is absorbed by multi-frame consensus. If the seat stays uncertain for **~2 seconds** with cards present, a per-seat `SEAT_UNCERTAIN` alert plays a subtle visual/audio cue and prompts a one-click manual entry for that seat only. There is no table-wide automatic pause (the manual **Pause OCR** button remains).
2. **Nickname Not Found on Table:** Fires when screen capture starts before the player sits down or the nickname is misspelled. *Behavior:* Displays a "Nickname not detected — counting table cards only" banner and lets the user manually click which box(es) are theirs.
3. **Dropped or Minimized Screen Stream:** Fires when the user closes the shared tab or revokes browser capture permissions mid-shoe. *Behavior:* Preserves the exact current RC, TC, and remaining card count and switches immediately into Manual Mode.
4. **Mid-Hand Misread or Misclick Recovery:** Fires when a `6` is misread as an `8` or the user taps the wrong key. *Behavior:* Clicking **Undo Last Card** or clicking the specific card in a seat box removes or replaces it and recalculates RC, TC, remaining cards, and the active hand decision in place.
5. **Missed Cut Card / Shoe Shuffle Reset:** Fires when the dealer brings out a fresh shoe and an ad banner hides the shuffle animation from auto-detection. *Behavior:* Pressing the **New Shoe / Reset** button (or hotkey) resets remaining cards to full shoe size, resets RC to 0 (or the Initial Running Count for KO/Red 7), and logs the finished shoe.
6. **Negative Count Floor vs. Wong-Out:** Fires when TC drops below the user's threshold (e.g., TC <= -2). *Behavior:* In "Wong Out" mode, the bet display flashes **SIT OUT / LEAVE TABLE**; in "Play All / Minimum Floor" mode, it locks the recommended wager at **1 unit (table minimum)** and never suggests 0 or negative units.
7. **Split Hands & ENHC Exposure:** Fires when the player splits pairs (up to configured max hands or single-card Resplit Aces) or faces a dealer 10/Ace under European No Hole Card rules. *Behavior:* Tracks and highlights decisions sequentially per active split hand, and suppresses aggressive doubles/splits against dealer 10/Ace when ENHC rules make them -EV.

---

## 8. Constraints and Assumptions

### Constraints (Final Decisions)
- **Frontend:** React + TypeScript + Vite with Tailwind CSS and shadcn/ui, optimized for a low-contrast, single-screen dark/stealth desktop layout with keyboard hotkeys plus a responsive mobile/tablet manual layout.
- **Backend & Calculation Engine:** Python (FastAPI) with NumPy/Numba for real-time EV, RoR, count, and strategy computations.
- **Screen Tracking Pipeline:** Browser Screen Capture API (`getDisplayMedia`) piped strictly to a local vision/OCR service. Raw video frames must be processed exclusively in RAM and discarded immediately—never written to disk and never sent to third-party cloud APIs.
- **Storage:** Single-file local SQLite database (no external database server) persisting only rule presets, custom side-bet paytables, layout calibration presets, custom bet spreads, and summary session logs.
- **Local Network Companion Access:** Local server binds to `0.0.0.0` on the local Wi-Fi/LAN with an optional PIN/token gate so a mobile/tablet browser on the same network can open the manual companion view directly without external cloud relays.

### Assumptions
- Automated OCR runs on a desktop browser capturing an unobstructed 1080p stream of a standard 7-seat table; mobile/tablet devices operate in manual companion mode connected to the user's local service.
- Standard published index sets (Illustrious 18, Fab 4, and system equivalents) provide sufficient EV capture for v1 live turn decisions without requiring multi-second per-hand simulations.

---

## 9. Success Criteria

- **Decision Latency:** End-to-end time from card dealt on screen (or manual keypress) to updated RC/TC and highlighted Final Decision is consistently **under 300–500 ms**.
- **OCR Recognition Accuracy:** Achieves **>= 98% card rank (and Red/Black 7 color) recognition accuracy** across a full shoe on a standard 1080p Evolution or Pragmatic Play stream under normal stream quality.
- **Mathematical Accuracy:** Pre-shoe baseline EV/hr, Risk of Ruin (%), and True Count distribution match **CVCX benchmarks within ±1–2%** across identical deck counts, penetrations, rule sets, and bet spreads.
- **Zero Data Leakage:** Verified zero outbound external network requests during live tracking and zero image/frame files written to disk during or after a captured shoe.

---

## 10. Open Questions

All initial open questions have been resolved for MVP:

1. **Side-Bet Paytable Defaults (Resolved):** Ship standard Evolution / Pragmatic Play presets by default (Perfect Pairs: `25:1 / 12:1 / 6:1`; 21+3: `100:1 / 40:1 / 30:1 / 10:1 / 5:1`), with custom paytable overrides supported in Pre-Shoe Configuration.
2. **LAN Binding for Tablet Companion Mode (Resolved):** Bind the local web server to `0.0.0.0` with an optional PIN/token so mobile/tablet browsers on the same Wi-Fi network can open the manual companion view directly with zero cloud relays.
3. **Studio Layout Calibration (Resolved):** Ship default region presets for standard Evolution and Pragmatic Play 7-seat layouts alongside a quick one-time visual bounding-box calibration overlay (Dealer / My Seat / Other Seats) so studio layout shifts can be re-mapped in seconds. (Task 8.1 update: layouts are now auto-detected from the live stream; the bounding-box overlay is an optional fine-tune override.)
