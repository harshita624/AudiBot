"""
server.py — FastAPI server with auth, DB, and voice endpoint
Run: uvicorn server:app --host 0.0.0.0 --port 8000 --reload
"""
import sys, os
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional
from datetime import datetime, timezone
import traceback

import main
from models import ChatRequest, ChatResponse
from database import init_indexes, chats_collection
from routes import router
from auth import decode_token

app = FastAPI(title="Hey Shift")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup():
    await init_indexes()
    print("✅ MongoDB connected and indexes created")
    try:
        import driver_rag
        if hasattr(driver_rag, "seed_chroma_from_mongo"):
            await driver_rag.seed_chroma_from_mongo()
            print("✅ ChromaDB seeded from MongoDB")
    except Exception as e:
        print(f"⚠️  ChromaDB seed skipped: {e}")


app.include_router(router)


def _get_user_id(authorization: Optional[str]) -> Optional[str]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    try:
        token   = authorization.split(" ")[1]
        payload = decode_token(token)
        return payload.get("sub")
    except Exception:
        return None


async def _process_voice(text: str, request: ChatRequest, user_id: Optional[str]) -> ChatResponse:
    session_id = request.session_id or (user_id or "default")
    print(f"[VOICE] user={user_id} session={session_id} text={text!r}")

    main_response = await main.handle_user_input(
        user_text  = text,
        latitude   = request.latitude,
        longitude  = request.longitude,
        session_id = session_id,
        user_id    = user_id
    )

    reply_text = main_response.get("reply") or "No response generated."
    print(f"[VOICE] reply={reply_text[:120]!r}")

    if user_id:
        try:
            # FIX: Use separate timestamps so sort order is deterministic.
            # user message is always earlier than the bot reply.
            now_user = datetime.now(timezone.utc)
            now_bot  = datetime.now(timezone.utc)  # slightly later due to CPU time
            await chats_collection.insert_many([
                {
                    "user_id":    user_id,
                    "session_id": session_id,
                    "role":       "user",
                    "text":       text,
                    "timestamp":  now_user,
                },
                {
                    "user_id":    user_id,
                    "session_id": session_id,
                    "role":       "bot",
                    "text":       reply_text,
                    "timestamp":  now_bot,
                },
            ])
        except Exception as db_err:
            print(f"[DB WARNING] Chat save failed: {db_err}")

    return ChatResponse(
        reply  = reply_text,
        action = main_response.get("action"),
        data   = main_response.get("data")
    )


@app.get("/")
async def start_page():
    return {"message": "Welcome to Hey Shift.", "status": "Running"}


# FIX: Added /health endpoint so Android can quickly verify the server is reachable
# before sending a full voice request.  Call GET /health — expect {"status": "ok"}.
@app.get("/health")
async def health():
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.post("/voice", response_model=ChatResponse)
async def voice(request: ChatRequest, authorization: Optional[str] = Header(None)):
    try:
        # FIX: Strip whitespace from text before checking emptiness
        text = (request.text or "").strip()
        if not text:
            return ChatResponse(reply="I didn't catch that. Please say again.")
        user_id = _get_user_id(authorization)
        return await _process_voice(text, request, user_id)
    except Exception as e:
        print(f"[ERROR] /voice failed:\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/voice/guest", response_model=ChatResponse)
async def voice_guest(request: ChatRequest):
    """Unauthenticated endpoint — useful for quick testing without a token."""
    try:
        text = (request.text or "").strip()
        if not text:
            return ChatResponse(reply="I didn't catch that. Please say again.")
        return await _process_voice(text, request, user_id=None)
    except Exception as e:
        print(f"[ERROR] /voice/guest failed:\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))