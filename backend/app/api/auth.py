"""Authentication, registration, OTP demo login, password reset, refresh rotation, and profile management."""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import (
    BuyerProfile, FarmerProfile, OTPCode, RefreshToken, SellerProfile, User, get_db,
)
from ..notifications import create_notification
from ..rewards import award_points, points_balance
from ..schemas import (
    LoginPasswordIn, OTPRequestIn, OTPVerifyIn, PasswordResetIn,
    ProfileUpdateIn, RefreshIn, RegisterIn,
)
from ..security import (
    VALID_ROLES, check_rate_limit, current_user, decode_token, hash_password,
    make_access_token, make_refresh_token, verify_password, write_audit_log,
)
from ..config import LANGUAGES_22, get_settings
from ..wallet import get_or_create_wallet

router = APIRouter(prefix="/api", tags=["Auth & Profile"])
settings = get_settings()


def _calc_farmer_completion(u: User, fp: FarmerProfile | None) -> int:
    if not fp:
        return 20
    fields = [u.name, u.email, fp.village, fp.district, fp.state, fp.pin_code, fp.primary_crops, fp.land_area_acres]
    filled = sum(1 for v in fields if v not in (None, ""))
    return max(20, min(100, int(round(filled / len(fields) * 100))))


def _user_payload(db: Session, u: User) -> dict:
    fp = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == u.id))
    bp = db.scalar(select(BuyerProfile).where(BuyerProfile.user_id == u.id))
    sp = db.scalar(select(SellerProfile).where(SellerProfile.user_id == u.id))
    return {
        "id": u.id,
        "phone": u.phone,
        "email": u.email,
        "name": u.name,
        "role": u.role,
        "preferred_language": u.preferred_language,
        "is_verified": u.is_verified,
        "phone_verified": u.phone_verified,
        "points": points_balance(db, u.id) if u.role == "farmer" else 0,
        "farmer_profile": {
            "village": fp.village,
            "district": fp.district,
            "state": fp.state,
            "pin_code": fp.pin_code,
            "primary_crops": fp.primary_crops,
            "land_area_acres": fp.land_area_acres,
            "farming_type": fp.farming_type,
            "profile_completion_pct": fp.profile_completion_pct,
        } if fp else None,
        "buyer_profile": {
            "company_name": bp.company_name,
            "business_address": bp.business_address,
            "buyer_category": bp.buyer_category,
            "verification_doc_ref": bp.verification_doc_ref,
            "gst_or_license_no": bp.gst_or_license_no,
        } if bp else None,
        "seller_profile": {
            "business_name": sp.business_name,
            "address": sp.address,
            "gst_number": sp.gst_number,
        } if sp else None,
    }


def _issue_tokens(db: Session, u: User) -> dict:
    access = make_access_token(u)
    refresh, jti, exp = make_refresh_token(u)
    db.add(RefreshToken(user_id=u.id, token_jti=jti, expires_at=exp))
    db.commit()
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "user": _user_payload(db, u),
    }


@router.post("/auth/register")
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(f"reg:{request.client.host if request.client else 'local'}", max_calls=20)
    role = body.role if body.role in VALID_ROLES - {"admin"} else "farmer"
    if db.scalar(select(User).where(User.phone == body.phone)):
        raise HTTPException(status_code=409, detail="Mobile number is already registered")
    if body.email and db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(status_code=409, detail="Email is already registered")

    lang = body.preferred_language if body.preferred_language in LANGUAGES_22 else "kn"
    u = User(
        phone=body.phone.strip(),
        email=body.email.strip() if body.email else None,
        name=body.name.strip(),
        role=role,
        password_hash=hash_password(body.password),
        preferred_language=lang,
        is_verified=(role == "farmer"),  # Farmers get free immediate marketplace access
        phone_verified=settings.DEMO_MODE,
    )
    db.add(u)
    db.flush()

    if role == "farmer":
        fp = FarmerProfile(
            user_id=u.id,
            village=body.village,
            district=body.district,
            state=body.state or "Karnataka",
            pin_code=body.pin_code,
        )
        fp.profile_completion_pct = _calc_farmer_completion(u, fp)
        db.add(fp)
        award_points(db, u.id, 20, "Free farmer registration welcome bonus", dedupe_key=f"welcome-{u.id}")
        create_notification(db, u.id, "reward_points", "Welcome to AgriConnect!", "Registration is free. Earned +20 loyalty points.")
    elif role == "buyer":
        db.add(BuyerProfile(
            user_id=u.id,
            company_name=body.company_name or body.name,
            business_address=body.business_address,
            buyer_category=body.buyer_category or "Wholesaler",
        ))
        get_or_create_wallet(db, u.id)
    elif role == "equipment_seller":
        db.add(SellerProfile(
            user_id=u.id,
            business_name=body.company_name or body.name,
            address=body.business_address,
        ))

    write_audit_log(db, u.id, "user_registered", "user", u.id, f"role={role}")
    return _issue_tokens(db, u)


@router.post("/auth/login")
def login_password(body: LoginPasswordIn, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(f"login:{request.client.host if request.client else 'local'}", max_calls=30)
    u = db.scalar(select(User).where(User.phone == body.phone.strip()))
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(status_code=401, detail="Invalid mobile number or password")
    if not u.is_active:
        raise HTTPException(status_code=403, detail="Account is suspended")
    return _issue_tokens(db, u)


OTP_TTL_SECONDS = 300
OTP_MAX_ATTEMPTS = 5


def _hash_otp(phone: str, code: str) -> str:
    msg = f"{phone.strip()}:{code.strip()}".encode("utf-8")
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _issue_dynamic_otp(db: Session, phone: str) -> str:
    clean_phone = phone.strip()
    prior_rows = db.scalars(
        select(OTPCode).where(OTPCode.phone == clean_phone, OTPCode.used.is_(False))
    ).all()
    for row in prior_rows:
        row.used = True

    code = f"{secrets.randbelow(900000) + 100000}"
    db.add(OTPCode(
        phone=clean_phone,
        code_hash=_hash_otp(clean_phone, code),
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=OTP_TTL_SECONDS),
    ))
    db.commit()
    return code


def _verify_and_consume_otp(db: Session, phone: str, code: str) -> None:
    clean_phone = phone.strip()
    row = db.scalar(
        select(OTPCode)
        .where(OTPCode.phone == clean_phone, OTPCode.used.is_(False))
        .order_by(OTPCode.id.desc())
    )
    if not row:
        raise HTTPException(status_code=400, detail="No active OTP found. Please request a new OTP.")

    exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if exp <= datetime.now(timezone.utc):
        row.used = True
        db.commit()
        raise HTTPException(status_code=400, detail="OTP has expired. Please request a new OTP.")

    if row.attempts >= OTP_MAX_ATTEMPTS:
        row.used = True
        db.commit()
        raise HTTPException(status_code=400, detail="Too many failed OTP attempts. Please request a new OTP.")

    expected_hash = _hash_otp(clean_phone, code)
    if not hmac.compare_digest(row.code_hash, expected_hash):
        row.attempts += 1
        if row.attempts >= OTP_MAX_ATTEMPTS:
            row.used = True
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid OTP code")

    row.used = True


@router.post("/auth/request-otp")
def request_otp(body: OTPRequestIn, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(f"otp:{request.client.host if request.client else 'local'}", max_calls=20)
    if not settings.DEMO_MODE:
        raise HTTPException(status_code=501, detail="Production SMS OTP provider not configured")
    code = _issue_dynamic_otp(db, body.phone)
    return {
        "sent": True,
        "demo_mode": True,
        "demo_otp": code,
        "expires_in_seconds": OTP_TTL_SECONDS,
        "notice": "Development mode: a fresh 6-digit OTP has been generated (valid for 5 minutes).",
    }


@router.post("/auth/verify-otp")
def verify_otp(body: OTPVerifyIn, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(f"verify:{request.client.host if request.client else 'local'}", max_calls=30)
    _verify_and_consume_otp(db, body.phone, body.otp)

    u = db.scalar(select(User).where(User.phone == body.phone.strip()))
    if not u:
        if not body.name:
            raise HTTPException(status_code=404, detail="new_user")
        role = body.role if body.role in VALID_ROLES - {"admin"} else "farmer"
        lang = body.preferred_language if body.preferred_language in LANGUAGES_22 else "kn"
        u = User(
            phone=body.phone.strip(),
            name=body.name.strip(),
            role=role,
            preferred_language=lang,
            is_verified=(role == "farmer"),
            phone_verified=True,
        )
        db.add(u)
        db.flush()
        if role == "farmer":
            db.add(FarmerProfile(user_id=u.id, profile_completion_pct=30))
            award_points(db, u.id, 20, "Free farmer registration welcome bonus", dedupe_key=f"welcome-{u.id}")
        elif role == "buyer":
            db.add(BuyerProfile(user_id=u.id, company_name=body.name.strip()))
            get_or_create_wallet(db, u.id)
    if not u.is_active:
        raise HTTPException(status_code=403, detail="Account is suspended")
    u.phone_verified = True
    return _issue_tokens(db, u)


@router.post("/auth/password-reset")
def password_reset(body: PasswordResetIn, db: Session = Depends(get_db)):
    _verify_and_consume_otp(db, body.phone, body.otp)
    u = db.scalar(select(User).where(User.phone == body.phone.strip()))
    if not u:
        raise HTTPException(status_code=404, detail="Account not found")
    u.password_hash = hash_password(body.new_password)
    write_audit_log(db, u.id, "password_reset", "user", u.id)
    db.commit()
    return {"ok": True, "message": "Password updated successfully"}


@router.post("/auth/refresh")
def refresh_access_token(body: RefreshIn, db: Session = Depends(get_db)):
    data = decode_token(body.refresh_token, expected_type="refresh")
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_jti == data["jti"]))
    if not rt or rt.revoked:
        raise HTTPException(status_code=401, detail="Refresh token has been revoked")
    exp = rt.expires_at if rt.expires_at.tzinfo else rt.expires_at.replace(tzinfo=timezone.utc)
    if exp <= datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Refresh token expired")
    rt.revoked = True
    u = db.get(User, int(data["sub"]))
    if not u or not u.is_active:
        raise HTTPException(status_code=401, detail="Account unavailable")
    return _issue_tokens(db, u)


@router.post("/auth/logout")
def logout(body: RefreshIn, db: Session = Depends(get_db)):
    try:
        data = decode_token(body.refresh_token, expected_type="refresh")
        rt = db.scalar(select(RefreshToken).where(RefreshToken.token_jti == data["jti"]))
        if rt:
            rt.revoked = True
            db.commit()
    except HTTPException:
        pass
    return {"ok": True}


@router.get("/me")
def get_me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _user_payload(db, user)


@router.put("/me")
def update_me(body: ProfileUpdateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.name:
        user.name = body.name.strip()
    if body.email is not None:
        user.email = body.email.strip() or None
    if body.preferred_language and body.preferred_language in LANGUAGES_22:
        user.preferred_language = body.preferred_language

    if user.role == "farmer":
        fp = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == user.id))
        if not fp:
            fp = FarmerProfile(user_id=user.id)
            db.add(fp)
        for field in ("village", "district", "state", "pin_code", "primary_crops", "land_area_acres", "farming_type"):
            val = getattr(body, field)
            if val is not None:
                setattr(fp, field, val)
        fp.profile_completion_pct = _calc_farmer_completion(user, fp)
        if fp.profile_completion_pct >= 80:
            award_points(db, user.id, 30, "Completed farmer profile", dedupe_key=f"profile-80-{user.id}")
    elif user.role == "buyer":
        bp = db.scalar(select(BuyerProfile).where(BuyerProfile.user_id == user.id))
        if not bp:
            bp = BuyerProfile(user_id=user.id)
            db.add(bp)
        for field in ("company_name", "business_address", "buyer_category", "verification_doc_ref", "gst_or_license_no"):
            val = getattr(body, field)
            if val is not None:
                setattr(bp, field, val)
    elif user.role == "equipment_seller":
        sp = db.scalar(select(SellerProfile).where(SellerProfile.user_id == user.id))
        if sp:
            for field in ("business_name", "address", "gst_number"):
                val = getattr(body, field)
                if val is not None:
                    setattr(sp, field, val)

    db.commit()
    return _user_payload(db, user)
