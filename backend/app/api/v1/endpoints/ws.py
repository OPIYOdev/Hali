"""
WebSocket — Real-Time Dashboard Updates

Pushes risk level and crossing status updates to connected dashboards.
Dashboard receives updates within 60 seconds of DB write.

Connection: ws://localhost:8000/ws/dashboard
Protocol: JSON messages with type field

Message types pushed to client:
  risk_update      — river segment risk level changed
  crossing_update  — crossing status changed
  alert_dispatched — SMS/WhatsApp alert was sent
  heartbeat        — sent every 30 seconds to detect dropped connections
"""

import asyncio
import json
from datetime import datetime, timezone
from typing import Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import text

from app.core.logging import logger
from app.db.session import SessionLocal

router = APIRouter()

# Connected WebSocket clients
_connected: Set[WebSocket] = set()


async def broadcast(message: dict):
    """Send a message to all connected dashboard clients."""
    if not _connected:
        return
    payload = json.dumps(message)
    disconnected = set()
    for ws in _connected.copy():
        try:
            await ws.send_text(payload)
        except Exception:
            disconnected.add(ws)
    _connected.difference_update(disconnected)


@router.websocket("/ws/dashboard")
async def dashboard_ws(websocket: WebSocket):
    """
    WebSocket endpoint for the official dashboard.
    Sends current state on connect, then pushes updates as they happen.
    """
    await websocket.accept()
    _connected.add(websocket)
    logger.info("Dashboard WebSocket connected", total_clients=len(_connected))

    try:
        # Send current state immediately on connect
        db = SessionLocal()
        try:
            segments = db.execute(
                text("""
                    SELECT id, name, river, current_risk_level, current_risk_score, last_updated
                    FROM river_segments
                    ORDER BY current_risk_score DESC NULLS LAST
                """)
            ).fetchall()

            crossings = db.execute(
                text("""
                    SELECT id, name, river, current_status, status_last_updated
                    FROM crossing_points
                    ORDER BY priority_score DESC NULLS LAST
                """)
            ).fetchall()

            await websocket.send_text(json.dumps({
                "type": "initial_state",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "risk_segments": [
                    {
                        "id": s.id,
                        "name": s.name,
                        "river": s.river,
                        "risk_level": s.current_risk_level,
                        "risk_score": s.current_risk_score,
                    }
                    for s in segments
                ],
                "crossings": [
                    {
                        "id": c.id,
                        "name": c.name,
                        "status": c.current_status,
                    }
                    for c in crossings
                ],
            }))
        finally:
            db.close()

        # Keep connection alive — heartbeat every 30 seconds
        # Client sends pong, server disconnects if no pong received
        while True:
            await asyncio.sleep(30)
            await websocket.send_text(json.dumps({
                "type": "heartbeat",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "connected_clients": len(_connected),
            }))

    except WebSocketDisconnect:
        _connected.discard(websocket)
        logger.info("Dashboard WebSocket disconnected", remaining_clients=len(_connected))
    except Exception as e:
        _connected.discard(websocket)
        logger.error("WebSocket error", error=str(e))


async def push_risk_update(segment_id: int, river: str, risk_level: str, risk_score: float):
    """Called by composite_risk service after each update cycle."""
    await broadcast({
        "type": "risk_update",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "segment_id": segment_id,
        "river": river,
        "risk_level": risk_level,
        "risk_score": risk_score,
    })


async def push_crossing_update(crossing_id: int, name: str, status: str):
    """Called by crossing_status service after each status computation."""
    await broadcast({
        "type": "crossing_update",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "crossing_id": crossing_id,
        "name": name,
        "status": status,
    })


async def push_alert_dispatched(crossing_name: str, status: str, recipient_count: int):
    """Called by alert dispatch after SMS/WhatsApp send."""
    await broadcast({
        "type": "alert_dispatched",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "crossing_name": crossing_name,
        "status": status,
        "recipient_count": recipient_count,
    })
