# AGENTS.md — Project Rules

## Project Overview
A local-only web application for experienced solo advantage players in classic 7-seat online live-dealer blackjack, automating card tracking via RAM-only screen vision or manual input to output real-time counts, EV, RoR, bet sizing, side-bet edges, and count-adjusted playing decisions. It runs on a single Linux machine with an optional local-Wi-Fi mobile/tablet companion—see [PRD](docs/PRD.md), [DESIGN](docs/DESIGN.md), and [PLAN](docs/PLAN.md) for full specifications.

## Locked Stack & Dependencies
- **Frontend:** React + TypeScript + Vite + Tailwind CSS + shadcn/ui (`frontend/`)
- **Backend:** Python FastAPI + NumPy + Numba + OpenCV + RapidOCR + rapidfuzz (`backend/`)
- **Storage:** Single-file SQLite at `backend/data/app.db` (presets, calibrations, settings, and session summaries only)
- **Networking:** `0.0.0.0` LAN binding (Vite proxies `/api` and `/ws` to `127.0.0.1:8000`; optional 6-digit PIN/token for LAN clients)
- **Rule:** **Do not add a library or dependency without asking me first.**

## Run & Test Commands (Linux)
- **Backend** (inside `backend/`): `uvicorn app.main:app --host 0.0.0.0 --port 8000`
- **Frontend** (inside `frontend/`): `npm run dev -- --host 0.0.0.0 --port 5173`
- **Backend tests** (inside `backend/`): `pytest -v`
- **Frontend tests** (inside `frontend/`): `npm test`

## Working Loop
1. Execute **strictly one task** from [docs/PLAN.md](docs/PLAN.md) at a time.
2. Write a short implementation plan before editing code.
3. Run the relevant test suite(s) after every change.
4. Do not move to the next task while any test fails.

## Hard "Never" Guardrails
- **Never** build anything outside the MVP scope (no multi-table sync, cloud accounts/sync, non-classic blackjack variants, automated mouse-clicking/auto-betting, or Docker).
- **Never** write raw video frames, card screenshots, or per-hand card histories to disk (`cv2.imwrite`, temp files, or SQLite blobs)—all screen capture frames must remain strictly RAM-only.
- **Never** send screen frames, session logs, or user data to any external/third-party service or cloud API.
- **Never** hardcode PINs, tokens, or secrets in source code.
- **Never** delete or rewrite `docs/PRD.md`, `docs/DESIGN.md`, or `docs/PLAN.md` without asking first.

## Change Protocol
When an architectural or scope decision changes, update `docs/PRD.md` or `docs/DESIGN.md` first, then update the code.
