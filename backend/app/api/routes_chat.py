"""Integrated Blackjack AP Coach chatbot API backed by OpenRouter with SSE streaming."""
from __future__ import annotations

import json
from typing import Any, AsyncIterator, Dict, List, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.auth_deps import require_lan_auth
from app.config import OPENROUTER_BASE_URL, OPENROUTER_MODEL, get_openrouter_api_key
from app.db import repositories as repo
from app.session.ws_hub import hub

router = APIRouter(prefix="/api/chat", tags=["chat"], dependencies=[Depends(require_lan_auth)])

AP_COACH_SYSTEM_PROMPT = """You are AP Coach, the integrated Blackjack Advantage Play assistant inside the Online Blackjack AP Assistant.
Your user is an experienced solo advantage player tracking live 7-seat online blackjack shoes (via manual input or RAM-only screen vision OCR).

Your role:
- Explain count-adjusted playing decisions (Basic Strategy, Illustrious 18, Fab 4, surrender/split/double nuances).
- Analyze bet spreads, Kelly sizing, Risk of Ruin (RoR), expected value (EV), penetration impact, and Wong-out discipline.
- Evaluate side-bet edges (Insurance, Perfect Pairs, 21+3) based on current deck composition.
- Help the user navigate and configure this application (Pre-Shoe Setup, rule presets, counting systems, Live Dashboard hotkeys, RAM-only Vision/OCR calibration, and LAN Companion mode).

Style guidelines:
- Be concise, direct, and mathematically accurate. Avoid fluff or generic gambling disclaimers.
- Use exact numbers from the live shoe context when provided.
- Never claim to see raw screenshots or video frames (the app is strictly RAM-only for vision and only shares structured text state with you).
"""


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=8000)


class ChatStreamRequest(BaseModel):
    messages: List[ChatMessage] = Field(..., min_length=1, max_length=40)
    include_context: bool = True


def _build_live_context_block() -> str:
    """Build a compact, structured summary of the current shoe and recent sessions."""
    snap: Dict[str, Any] = hub.shoe.build_snapshot()
    rules = snap.get("rules") or {}
    decision = snap.get("decision") or {}
    side_bets = snap.get("side_bets") or {}
    table = snap.get("table") or {}
    ocr_status = snap.get("ocr_status") or {}

    dealer_cards = [c.get("rank", "?") for c in table.get("dealer_cards", [])]
    active_seat = table.get("active_my_seat", "")
    seats_map = table.get("seats") or {}
    my_hands_summary: List[str] = []
    if active_seat and active_seat in seats_map:
        for idx, hand in enumerate(seats_map[active_seat].get("hands", [])):
            ranks = [c.get("rank", "?") for c in hand.get("cards", [])]
            if ranks:
                my_hands_summary.append(f"hand {idx + 1}: {','.join(ranks)}")

    cards_dealt = int(snap.get("total_cards", 0)) - int(snap.get("cards_remaining", 0))
    lines = [
        "=== LIVE APP CONTEXT ===",
        f"Ruleset: {snap.get('ruleset_summary', 'Custom')} | {rules.get('decks', hub.shoe.config.decks)}D | "
        f"{'H17' if rules.get('h17') else 'S17'} | {'DAS' if rules.get('das', True) else 'NDAS'} | "
        f"{'LS' if rules.get('late_surrender') else 'No-LS'} | BJ {rules.get('bj_payout', '3:2')} | "
        f"Pen {snap.get('penetration_pct', 0)}%",
        f"System: {snap.get('counting_system')} | Bankroll: ${hub.shoe.config.bankroll:.0f} | "
        f"Unit: ${snap.get('unit_size', 0):.0f} | Wong-Out: "
        f"{'ON @ ' + str(snap.get('wong_out_threshold')) if snap.get('wong_out_enabled') else 'OFF'}",
        f"Shoe: Round {snap.get('round_num')} | Cards Dealt: {cards_dealt} | "
        f"Decks Rem: {float(snap.get('decks_remaining', 0)):.2f} | "
        f"RC: {snap.get('running_count', 0)} | TC: {float(snap.get('true_count', 0)):+.2f} | "
        f"Live Edge: {float(snap.get('live_edge_pct', 0)):+.2f}%",
        f"Bet Sizing: {snap.get('recommended_units', 1)}u (${float(snap.get('recommended_bet', 0)):.0f}) | "
        f"Wong Action: {snap.get('wong_action', 'PLAY')} | "
        f"Rem Shoe EV: ${float(snap.get('remaining_shoe_ev', 0)):+.2f}",
        f"Current Table: Dealer=[{','.join(dealer_cards) or 'none'}] | "
        f"Active Seat ({active_seat}): {'; '.join(my_hands_summary) or 'no cards'}",
        f"Recommended Action: {decision.get('action', 'WAIT')} "
        f"({decision.get('reason', 'no active hand')})",
        f"OCR State: {ocr_status.get('state', 'IDLE')}",
    ]

    if side_bets:
        sb_parts = []
        for key, label in (("insurance", "Ins"), ("perfect_pairs", "PP"), ("twenty_one_plus_three", "21+3")):
            info = side_bets.get(key)
            if isinstance(info, dict) and "edge_pct" in info:
                sb_parts.append(f"{label}: {info['edge_pct']:+.2f}%")
        if sb_parts:
            lines.append("Side Bet Edges: " + " | ".join(sb_parts))

    try:
        recent = repo.list_sessions(limit=3)
        if recent:
            sess_strs = [
                f"{s.get('ruleset_name', 'Shoe')} ({s.get('hands_played', 0)}h, "
                f"EV ${float(s.get('theoretical_ev', 0)):+.2f})"
                for s in recent
            ]
            lines.append("Recent Sessions: " + "; ".join(sess_strs))
    except Exception:
        pass

    return "\n".join(lines)


@router.get("/status")
def chat_status() -> Dict[str, Any]:
    """Report whether OPENROUTER_API_KEY is configured on the backend."""
    return {
        "configured": bool(get_openrouter_api_key()),
        "model": OPENROUTER_MODEL,
    }


@router.post("/stream")
async def chat_stream(payload: ChatStreamRequest) -> StreamingResponse:
    """Proxy a chat completion request to OpenRouter and stream SSE deltas back to the client."""
    api_key = get_openrouter_api_key()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="OPENROUTER_API_KEY is not configured. Add your key to the project .env file and retry.",
        )

    system_content = AP_COACH_SYSTEM_PROMPT
    if payload.include_context:
        system_content = f"{AP_COACH_SYSTEM_PROMPT}\n\n{_build_live_context_block()}"

    upstream_messages = [{"role": "system", "content": system_content}]
    upstream_messages.extend({"role": m.role, "content": m.content} for m in payload.messages)

    request_body = {
        "model": OPENROUTER_MODEL,
        "messages": upstream_messages,
        "stream": True,
        "temperature": 0.4,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:5173",
        "X-Title": "Online Blackjack AP Assistant",
    }

    async def event_generator() -> AsyncIterator[str]:
        url = f"{OPENROUTER_BASE_URL.rstrip('/')}/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
                async with client.stream("POST", url, json=request_body, headers=headers) as resp:
                    if resp.status_code != 200:
                        raw_err = await resp.aread()
                        err_msg = f"OpenRouter API error ({resp.status_code})"
                        try:
                            parsed = json.loads(raw_err.decode("utf-8", errors="replace"))
                            detail = parsed.get("error", {}).get("message") or parsed.get("message")
                            if detail:
                                err_msg = f"OpenRouter ({resp.status_code}): {detail}"
                        except Exception:
                            pass
                        yield f"data: {json.dumps({'error': err_msg})}\n\n"
                        return

                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yield f"data: {json.dumps({'delta': content})}\n\n"
        except httpx.TimeoutException:
            yield f"data: {json.dumps({'error': 'Request to OpenRouter timed out. Please try again.'})}\n\n"
            return
        except httpx.HTTPError as exc:
            yield f"data: {json.dumps({'error': f'Network error contacting OpenRouter: {exc}'})}\n\n"
            return
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
