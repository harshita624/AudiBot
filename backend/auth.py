"""
auth.py — JWT token creation and verification
Fixed: Added explicit string conversion for MongoDB ObjectIds to prevent JSON serialization errors.
"""
from datetime import datetime, timedelta, timezone
from jose import JWTError, jwt
from passlib.context import CryptContext
from config import SECRET_KEY, ALGORITHM, ACCESS_TOKEN_EXPIRE_DAYS

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)

def create_access_token(data: dict) -> str:
    payload = data.copy()
    
    # --- CRITICAL FIX START ---
    # Ensure the 'sub' (user_id) is a string. 
    # MongoDB returns an ObjectId which causes the 'JSON serializable' crash.
    if "sub" in payload:
        payload["sub"] = str(payload["sub"])
    # --- CRITICAL FIX END ---

    # Using timezone-aware datetime is recommended for modern Python
    expire = datetime.now(timezone.utc) + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    payload.update({"exp": expire})
    
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        # This is caught by the _get_user_id helper in routes.py
        raise ValueError("Invalid or expired token")