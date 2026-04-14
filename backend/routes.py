# routes.py — Auth + Chat history + Session routes
# FIX 1: Removed duplicate /voice route — it lives in server.py only.
#         Having it here caused a route conflict AND the wrong kwarg names
#         (text/lat/lon instead of user_text/latitude/longitude) → 500 error.
from fastapi import APIRouter, HTTPException, Header
from typing import Optional, List
from datetime import datetime, timezone
import uuid

from models import (
    RegisterRequest, LoginRequest, TokenResponse,
    ChatMessage, ChatHistoryResponse, UserPreferences,
    ChatSession, SessionListResponse, ChatRequest
)
from database import users_collection, chats_collection
from auth import hash_password, verify_password, create_access_token, decode_token

router = APIRouter()

# ── HELPERS ───────────────────────────────────────────────────────────────────

def _get_user_id(authorization: Optional[str]) -> str:
    """Extracts user_id from Bearer token. Used by all protected routes."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid token")
    try:
        token = authorization.split(" ")[1]
        payload = decode_token(token)
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token payload")
        return str(user_id)
    except Exception:
        raise HTTPException(status_code=401, detail="Session expired or invalid")

# ── AUTH & PROFILE ────────────────────────────────────────────────────────────

@router.post("/auth/register", response_model=TokenResponse)
async def register(req: RegisterRequest):
    existing = await users_collection.find_one({"email": req.email})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user_id = str(uuid.uuid4())
    user_doc = {
        "_id":             user_id,
        "name":            req.name,
        "email":           req.email,
        "hashed_password": hash_password(req.password),
        "created_at":      datetime.now(timezone.utc),
        "is_active":       True,
    }
    await users_collection.insert_one(user_doc)
    token = create_access_token({"sub": user_id, "name": req.name})
    return TokenResponse(access_token=token, user_id=user_id, name=req.name)


@router.post("/auth/login", response_model=TokenResponse)
async def login(req: LoginRequest):
    user = await users_collection.find_one({"email": req.email})
    if not user or not verify_password(req.password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    user_id_str = str(user["_id"])
    token = create_access_token({"sub": user_id_str, "name": user["name"]})
    return TokenResponse(access_token=token, user_id=user_id_str, name=user["name"])


@router.get("/auth/me")
async def get_me(authorization: Optional[str] = Header(None)):
    """Returns profile data for ProfileActivity."""
    user_id = _get_user_id(authorization)
    user = await users_collection.find_one({"_id": user_id})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    created_at = user.get("created_at")
    created_str = (
        created_at.isoformat()
        if isinstance(created_at, datetime)
        else str(created_at or "")
    )
    return {
        "user_id":    str(user["_id"]),
        "name":       user.get("name", "Driver"),
        "email":      user.get("email", ""),
        "created_at": created_str,
    }

# ── CHAT HISTORY ──────────────────────────────────────────────────────────────

@router.get("/chat/history", response_model=ChatHistoryResponse)
async def get_chat_history(
    session_id: Optional[str] = None,
    limit: int = 50,
    authorization: Optional[str] = Header(None)
):
    user_id = _get_user_id(authorization)
    query = {"user_id": user_id}
    if session_id:
        query["session_id"] = session_id

    cursor = chats_collection.find(query).sort("timestamp", 1).limit(limit)
    messages = []
    async for doc in cursor:
        ts = doc.get("timestamp")
        messages.append(ChatMessage(
            role=doc["role"],
            text=doc["text"],
            timestamp=ts.isoformat() if isinstance(ts, datetime) else None
        ))
    return ChatHistoryResponse(messages=messages)

# ── SESSIONS ──────────────────────────────────────────────────────────────────

@router.get("/chat/sessions", response_model=SessionListResponse)
async def list_sessions(authorization: Optional[str] = Header(None)):
    user_id = _get_user_id(authorization)
    pipeline = [
        {"$match": {"user_id": user_id}},
        {"$sort":  {"timestamp": -1}},
        {"$group": {
            "_id":           "$session_id",
            "latest_ts":     {"$first": "$timestamp"},
            "message_count": {"$sum": 1},
        }},
        {"$sort": {"latest_ts": -1}},
        {"$limit": 50},
    ]
    sessions = []
    async for group in chats_collection.aggregate(pipeline):
        sid = group["_id"]
        if not sid:
            continue

        first_user = await chats_collection.find_one(
            {"user_id": user_id, "session_id": sid, "role": "user"},
            sort=[("timestamp", 1)]
        )
        title_text = (first_user or {}).get("text", f"Session {sid[:8]}")
        title = (title_text[:57] + "…") if len(title_text) > 60 else title_text

        last_bot = await chats_collection.find_one(
            {"user_id": user_id, "session_id": sid, "role": "bot"},
            sort=[("timestamp", -1)]
        )
        preview_text = (last_bot or {}).get("text", "No response yet")
        preview = (preview_text[:77] + "…") if len(preview_text) > 80 else preview_text

        ts = group.get("latest_ts")
        sessions.append(ChatSession(
            session_id    = sid,
            title         = title,
            preview       = preview,
            timestamp     = ts.isoformat() if ts else "",
            message_count = group.get("message_count", 0),
        ))
    return SessionListResponse(sessions=sessions)


@router.get("/chat/session/{session_id}")
async def get_session_messages(
    session_id: str,
    authorization: Optional[str] = Header(None)
):
    """Returns all messages for a single session (used by MainActivity.loadSessionMessages)."""
    user_id = _get_user_id(authorization)
    cursor = chats_collection.find(
        {"user_id": user_id, "session_id": session_id}
    ).sort("timestamp", 1)

    messages = []
    async for doc in cursor:
        ts = doc.get("timestamp")
        messages.append({
            "role":      doc["role"],
            "text":      doc["text"],
            "timestamp": ts.isoformat() if isinstance(ts, datetime) else None,
        })
    return {"messages": messages}


@router.delete("/chat/session/{session_id}")
async def delete_session(session_id: str, authorization: Optional[str] = Header(None)):
    user_id = _get_user_id(authorization)
    result = await chats_collection.delete_many(
        {"user_id": user_id, "session_id": session_id}
    )
    return {"deleted": result.deleted_count, "session_id": session_id}

# ── PREFERENCES ───────────────────────────────────────────────────────────────

@router.get("/preferences")
async def get_preferences(authorization: Optional[str] = Header(None)):
    user_id = _get_user_id(authorization)
    prefs = await users_collection.find_one({"_id": user_id}, {"preferences": 1})
    return (prefs or {}).get("preferences", {
        "language": "en", "tts_enabled": True,
        "wake_word_enabled": True, "theme": "dark"
    })


@router.put("/preferences")
async def update_preferences(
    prefs: UserPreferences,
    authorization: Optional[str] = Header(None)
):
    user_id = _get_user_id(authorization)
    await users_collection.update_one(
        {"_id": user_id},
        {"$set": {"preferences": prefs.dict(exclude={"user_id"})}}
    )
    return {"updated": True}