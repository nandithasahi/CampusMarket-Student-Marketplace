from collections import defaultdict
import uuid

from fastapi import WebSocket


class ConnectionManager:
    """Tracks active WebSocket connections grouped by conversation_id."""

    def __init__(self) -> None:
        self._rooms: dict[uuid.UUID, list[WebSocket]] = defaultdict(list)

    async def connect(self, conversation_id: uuid.UUID, websocket: WebSocket) -> None:
        await websocket.accept()
        self._rooms[conversation_id].append(websocket)

    def disconnect(self, conversation_id: uuid.UUID, websocket: WebSocket) -> None:
        conns = self._rooms.get(conversation_id)
        if not conns:
            return
        if websocket in conns:
            conns.remove(websocket)
        if not conns:
            self._rooms.pop(conversation_id, None)

    async def broadcast_json(self, conversation_id: uuid.UUID, payload: dict[str, object]) -> None:
        for ws in list(self._rooms.get(conversation_id, [])):
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(conversation_id, ws)


ws_manager = ConnectionManager()
