from fastapi import APIRouter, Depends, HTTPException, Response, Request
from pydantic import BaseModel, EmailStr
from datetime import datetime, timedelta
import jwt
import hashlib
import secrets
from app.api.dependencies import get_db, JWT_SECRET, JWT_ALGORITHM, User

try:
    from argon2 import PasswordHasher
    from argon2.exceptions import VerifyMismatchError
    HAS_ARGON = True
except ImportError:
    HAS_ARGON = False

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

if HAS_ARGON:
    ph = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
else:
    # Dummy mock hasher if Argon2 is not installed
    # Dummy mock hasher if Argon2 is not installed.
    # Uses PBKDF2 HMAC SHA-256 for secure hashing fallback (H2).
    class DummyHasher:
        def hash(self, password: str) -> str:
            salt = secrets.token_hex(16)
            h = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 100_000)
            return f"{salt}${h.hex()}"
        def verify(self, hash_str: str, password: str):
            if '$' not in hash_str:
                raise Exception("Invalid hash format")
            salt, stored = hash_str.split('$', 1)
            h = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 100_000)
            if h.hex() != stored:
                raise Exception("Mismatch")
        def check_needs_rehash(self, hash_str: str) -> bool:
            return False
    ph = DummyHasher()
    class VerifyMismatchError(Exception):
        pass

ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7

COOKIE_SETTINGS = {
    "httponly": True,
    "secure": False,  # Changed to False for localhost development/testing
    "samesite": "lax",
    "path": "/api",
}

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class LoginResponse(BaseModel):
    user_id: str
    email: str
    full_name: str
    role: str
    access_token: str
    expires_in: int

from pydantic import field_validator

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str

    @field_validator("password")
    @classmethod
    def password_strength(cls, v):
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one digit")
        return v

def _parse_dt(val):
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    try:
        return datetime.fromisoformat(val)
    except (ValueError, TypeError):
        return None

@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, response: Response, db=Depends(get_db)):
    # Simple check for users in mock DB
    user = await db.fetch_one("users WHERE email", {"email": body.email})
    
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    locked_until = _parse_dt(user.get("locked_until"))
    if locked_until and locked_until > datetime.utcnow():
        raise HTTPException(
            status_code=423,
            detail="Account locked",
        )

    try:
        ph.verify(user["password_hash"], body.password)
    except (VerifyMismatchError, Exception):
        failed_count = user.get("failed_login_count", 0) + 1
        updates = {"failed_login_count": failed_count}
        if failed_count >= 5:
            updates["locked_until"] = (datetime.utcnow() + timedelta(minutes=15)).isoformat()
        user.update(updates)
        raise HTTPException(status_code=401, detail="Invalid credentials")

    user.update({
        "failed_login_count": 0,
        "last_login_at": datetime.utcnow().isoformat()
    })

    access_token = _create_access_token(user)
    refresh_token = secrets.token_urlsafe(64)
    refresh_hash = hashlib.sha256(refresh_token.encode()).hexdigest()

    db.sessions[refresh_hash] = {
        "user_id": user["id"],
        "refresh_token_hash": refresh_hash,
        "expires_at": (datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)).isoformat(),
        "revoked_at": None,
    }

    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        **COOKIE_SETTINGS,
    )

    return LoginResponse(
        user_id=str(user["id"]),
        email=user["email"],
        full_name=user["full_name"],
        role=user["role"],
        access_token=access_token,
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )

@router.post("/register")
async def register(body: RegisterRequest, db=Depends(get_db)):
    # Check if user already exists
    existing = await db.fetch_one("users WHERE email", {"email": body.email})
    if existing:
        raise HTTPException(status_code=400, detail="User already registered")

    user_id = str(secrets.token_hex(16))
    pwd_hash = ph.hash(body.password)
    
    db.users[user_id] = {
        "id": user_id,
        "email": body.email,
        "email_verified": False,
        "password_hash": pwd_hash,
        "full_name": body.full_name,
        "role": "operator",  # C3: Hardcoded to operator to prevent role injection
        "locked_until": None,
        "failed_login_count": 0,
        "is_active": True,
    }
    
    return {"message": "Registration successful", "user_id": user_id}

@router.post("/refresh")
async def refresh_token(request: Request, response: Response, db=Depends(get_db)):
    old_token = request.cookies.get("refresh_token")
    if not old_token:
        raise HTTPException(status_code=401, detail="No refresh token")

    old_hash = hashlib.sha256(old_token.encode()).hexdigest()
    session = db.sessions.get(old_hash)

    if not session:
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    expires_at = _parse_dt(session.get("expires_at"))
    revoked_at = _parse_dt(session.get("revoked_at"))

    if revoked_at or (expires_at and expires_at < datetime.utcnow()):
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    # Revoke old session
    session.update({"revoked_at": datetime.utcnow().isoformat()})

    # Get user
    user = db.users.get(session["user_id"])
    if not user or not user.get("is_active"):
        raise HTTPException(status_code=401, detail="User not active")

    # Issue new tokens
    new_access = _create_access_token(user)
    new_refresh = secrets.token_urlsafe(64)
    new_refresh_hash = hashlib.sha256(new_refresh.encode()).hexdigest()

    db.sessions[new_refresh_hash] = {
        "user_id": user["id"],
        "refresh_token_hash": new_refresh_hash,
        "expires_at": (datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)).isoformat(),
        "revoked_at": None,
    }

    response.set_cookie(
        key="refresh_token",
        value=new_refresh,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        **COOKIE_SETTINGS,
    )

    return {"access_token": new_access, "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60}

@router.post("/logout")
async def logout(request: Request, response: Response, db=Depends(get_db)):
    token = request.cookies.get("refresh_token")
    if token:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        session = db.sessions.get(token_hash)
        if session:
            session.update({"revoked_at": datetime.utcnow().isoformat()})
    
    response.delete_cookie(key="refresh_token", path="/api")
    return {"message": "Logged out successfully"}

def _create_access_token(user) -> str:
    payload = {
        "sub": str(user["id"]),
        "email": user["email"],
        "role": user["role"],
        "iat": datetime.utcnow(),
        "exp": datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
