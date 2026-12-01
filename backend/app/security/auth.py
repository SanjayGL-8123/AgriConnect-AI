"""Security utilities: bcrypt hashing, JWT access/refresh tokens, RBAC, rate limiting, file validation."""
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
import uuid
import bcrypt
from fastapi import Depends, Header, HTTPException, UploadFile
import jwt
from sqlalchemy.orm import Session
from ..config import get_settings
from ..models import AuditLog, User, get_db

settings = get_settings()

VALID_ROLES = {"farmer", "buyer", "equipment_seller", "company_partner", "admin"}
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp"}

# Simple sliding-window rate limiter per client key
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def check_rate_limit(key: str, max_calls: int = 30, window_seconds: int = 60) -> None:
    now = time.monotonic()
    q = _RATE_BUCKETS[key]
    while q and now - q[0] > window_seconds:
        q.popleft()
    if len(q) >= max_calls:
        raise HTTPException(status_code=429, detail="Too many requests. Please wait a moment and try again.")
    q.append(now)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str | None) -> bool:
    if not hashed:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def make_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def make_refresh_token(user: User) -> tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    jti = uuid.uuid4().hex
    payload = {
        "sub": str(user.id),
        "jti": jti,
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256"), jti, exp


def decode_token(token: str, expected_type: str = "access") -> dict:
    try:
        data = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from exc
    if data.get("type") != expected_type:
        raise HTTPException(status_code=401, detail="Invalid token type")
    return data


def current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    data = decode_token(authorization[7:].strip(), expected_type="access")
    user = db.get(User, int(data["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account not found or suspended")
    return user


def require_roles(*roles: str):
    def _guard(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions for this role")
        return user
    return _guard


def write_audit_log(
    db: Session,
    actor_user_id: int | None,
    action: str,
    target_type: str,
    target_id: str | int | None = None,
    details: str | None = None,
) -> None:
    db.add(AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        details=details,
    ))


async def save_validated_image(file: UploadFile, subdir: str = "crops") -> str:
    """Validate extension, MIME type, byte size, and image integrity before writing to disk."""
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail="Only .jpg, .jpeg, .png, and .webp images are allowed")
    if file.content_type and file.content_type.lower() not in ALLOWED_IMAGE_MIMES:
        raise HTTPException(status_code=400, detail="Unsupported image MIME type")

    raw = await file.read()
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if not raw or len(raw) > max_bytes:
        raise HTTPException(status_code=400, detail=f"Image must be non-empty and under {settings.MAX_UPLOAD_MB} MB")

    # Decode via OpenCV when available to verify the payload is genuinely a valid image
    try:
        import cv2
        import numpy as np
        arr = np.frombuffer(raw, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid image")
    except ImportError:
        pass

    dest_dir = Path(settings.UPLOAD_DIR) / subdir
    dest_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{ext}"
    (dest_dir / filename).write_bytes(raw)
    return f"/uploads/{subdir}/{filename}"
