# models.py — FIX: Added ChatSession + SessionListResponse that routes.py needs
from pydantic import BaseModel, EmailStr
from typing import Optional, List
from datetime import datetime


class RegisterRequest(BaseModel):
    name: str
    email: EmailStr
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    name: str


class UserInDB(BaseModel):
    name: str
    email: str
    hashed_password: str
    created_at: datetime = datetime.utcnow()
    is_active: bool = True


class ChatMessage(BaseModel):
    role: str
    text: str
    timestamp: Optional[datetime] = None


class SaveChatRequest(BaseModel):
    user_id: str
    message: ChatMessage


class ChatHistoryResponse(BaseModel):
    messages: List[ChatMessage]


class UserPreferences(BaseModel):
    user_id: str
    language: str = "en"
    tts_enabled: bool = True
    wake_word_enabled: bool = True
    theme: str = "dark"


class LocationData(BaseModel):
    user_id: str
    latitude: float
    longitude: float
    label: Optional[str] = None
    timestamp: Optional[datetime] = None


class ChatRequest(BaseModel):
    text: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    session_id: str = "default"


class ChatResponse(BaseModel):
    reply: str
    action: Optional[str] = None
    data: Optional[dict] = None


# FIX: Added these two — routes.py imports them but they were missing from models.py
class ChatSession(BaseModel):
    session_id: str
    title: str
    preview: str
    timestamp: str
    message_count: int


class SessionListResponse(BaseModel):
    sessions: List[ChatSession]