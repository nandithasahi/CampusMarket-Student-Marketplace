import base64
from datetime import datetime
import json
import uuid

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
import jwt
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.marketplace import Listing
from app.models.social import Conversation, Message
from app.models.user import User
from app.schemas.social import (
    ConversationCreateRequest,
    ConversationResponse,
    MessageCreateRequest,
    MessageItemResponse,
    MessagePageResponse,
)
from app.services.ws_manager import ws_manager

router = APIRouter(prefix="/api/v1", tags=["chat"])

chat_rate_limiter = SlidingWindowRateLimiter(max_attempts=30, window_seconds=60)


def _require_participant(db: Session, conversation_id: uuid.UUID, user_id: uuid.UUID) -> Conversation:
    convo = db.get(Conversation, conversation_id)
    if convo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    if user_id not in (convo.buyer_id, convo.seller_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a participant in this conversation.",
        )
    return convo


def _encode_msg_cursor(created_at: datetime, msg_id: uuid.UUID) -> str:
    payload = {"created_at": created_at.isoformat(), "id": str(msg_id)}
    return base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")


def _decode_msg_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        return datetime.fromisoformat(data["created_at"]), uuid.UUID(data["id"])
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid pagination cursor."
        ) from exc


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def start_or_get_conversation(
    payload: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Conversation:
    """Start a conversation about a listing or return the existing thread."""
    listing = db.get(Listing, payload.listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")
    if listing.seller_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sellers cannot start a buyer chat on their own listing.",
        )

    existing = db.scalar(
        select(Conversation).where(
            Conversation.listing_id == listing.id,
            Conversation.buyer_id == current_user.id,
        )
    )
    if existing is not None:
        return existing

    convo = Conversation(
        listing_id=listing.id,
        buyer_id=current_user.id,
        seller_id=listing.seller_id,
    )
    db.add(convo)
    db.commit()
    db.refresh(convo)
    return convo


@router.get("/conversations", response_model=list[ConversationResponse])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Conversation]:
    """List all conversations where the current user is buyer or seller."""
    stmt = (
        select(Conversation)
        .where(
            or_(
                Conversation.buyer_id == current_user.id,
                Conversation.seller_id == current_user.id,
            )
        )
        .order_by(Conversation.created_at.desc())
    )
    return list(db.scalars(stmt).all())


@router.get("/conversations/{conversation_id}/messages", response_model=MessagePageResponse)
def list_messages(
    conversation_id: uuid.UUID,
    cursor: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessagePageResponse:
    """Fetch cursor-paginated messages for a conversation (participants only)."""
    _require_participant(db, conversation_id, current_user.id)

    stmt = select(Message).where(Message.conversation_id == conversation_id)
    if cursor is not None:
        cursor_dt, cursor_id = _decode_msg_cursor(cursor)
        stmt = stmt.where(
            or_(
                Message.created_at < cursor_dt,
                and_(Message.created_at == cursor_dt, Message.id < cursor_id),
            )
        )
    stmt = stmt.order_by(Message.created_at.desc(), Message.id.desc()).limit(limit + 1)
    rows = list(db.scalars(stmt).all())
    has_more = len(rows) > limit
    page_items = rows[:limit]
    next_cursor = (
        _encode_msg_cursor(page_items[-1].created_at, page_items[-1].id) if has_more else None
    )
    return MessagePageResponse(
        items=[MessageItemResponse.model_validate(m) for m in page_items],
        next_cursor=next_cursor,
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageItemResponse,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    conversation_id: uuid.UUID,
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Message:
    """Send a chat message via REST and broadcast to connected WebSocket clients."""
    _require_participant(db, conversation_id, current_user.id)
    chat_rate_limiter.check_and_record(f"chat:{current_user.id}")

    msg = Message(
        conversation_id=conversation_id,
        sender_id=current_user.id,
        body=payload.body,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)

    await ws_manager.broadcast_json(
        conversation_id,
        MessageItemResponse.model_validate(msg).model_dump(mode="json"),
    )
    return msg


@router.websocket("/ws/conversations/{conversation_id}")
async def chat_websocket(
    websocket: WebSocket,
    conversation_id: uuid.UUID,
    token: str = Query(...),
    db: Session = Depends(get_db),
) -> None:
    """Real-time WebSocket endpoint authenticated via ?token=<access_jwt>."""
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user = db.get(User, user_id)
    convo = db.get(Conversation, conversation_id)
    if (
        user is None
        or not user.is_active
        or convo is None
        or user.id not in (convo.buyer_id, convo.seller_id)
    ):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await ws_manager.connect(conversation_id, websocket)
    try:
        while True:
            raw = await websocket.receive_json()
            body = str(raw.get("body", "")).strip()
            if not body or len(body) > 2000:
                await websocket.send_json({"error": "Message must be 1-2000 characters."})
                continue
            try:
                chat_rate_limiter.check_and_record(f"chat:{user.id}")
            except HTTPException:
                await websocket.send_json({"error": "Rate limit exceeded. Slow down."})
                continue

            msg = Message(conversation_id=conversation_id, sender_id=user.id, body=body)
            db.add(msg)
            db.commit()
            db.refresh(msg)
            await ws_manager.broadcast_json(
                conversation_id,
                MessageItemResponse.model_validate(msg).model_dump(mode="json"),
            )
    except WebSocketDisconnect:
        ws_manager.disconnect(conversation_id, websocket)
