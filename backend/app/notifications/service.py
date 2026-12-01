"""Real-time WebSocket hub and persistent in-app notification service."""
import json
from fastapi import WebSocket
from sqlalchemy.orm import Session
from ..models import Notification


class LiveHub:
    """Broadcasts live bidding and notification events to connected WebSocket clients."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def broadcast(self, event: str, payload: dict) -> None:
        message = json.dumps({"event": event, "data": payload}, default=str)
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


hub = LiveHub()


def create_notification(
    db: Session,
    user_id: int,
    kind: str,
    title: str,
    message: str,
    channel: str = "in_app",
) -> Notification:
    note = Notification(
        user_id=user_id,
        kind=kind,
        title=title,
        message=message,
        channel=channel,
    )
    db.add(note)
    return note
