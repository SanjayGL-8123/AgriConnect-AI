"""Pydantic request/response schemas for AgriConnect AI."""
from datetime import date, datetime
from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    phone: str = Field(min_length=10, max_length=15)
    name: str = Field(min_length=2, max_length=120)
    role: str = Field(default="farmer")
    email: str | None = None
    password: str = Field(min_length=6, max_length=100)
    preferred_language: str = "kn"
    village: str | None = None
    district: str | None = None
    state: str | None = "Karnataka"
    pin_code: str | None = None
    company_name: str | None = None
    business_address: str | None = None
    buyer_category: str | None = "Wholesaler"


class LoginPasswordIn(BaseModel):
    phone: str
    password: str


class OTPRequestIn(BaseModel):
    phone: str = Field(min_length=10, max_length=15)


class OTPVerifyIn(BaseModel):
    phone: str = Field(min_length=10, max_length=15)
    otp: str = Field(min_length=4, max_length=8)
    name: str | None = None
    role: str | None = None
    preferred_language: str = "kn"


class PasswordResetIn(BaseModel):
    phone: str
    otp: str
    new_password: str = Field(min_length=6, max_length=100)


class RefreshIn(BaseModel):
    refresh_token: str


class ProfileUpdateIn(BaseModel):
    name: str | None = None
    email: str | None = None
    preferred_language: str | None = None
    village: str | None = None
    district: str | None = None
    state: str | None = None
    pin_code: str | None = None
    primary_crops: str | None = None
    land_area_acres: float | None = None
    farming_type: str | None = None
    company_name: str | None = None
    business_address: str | None = None
    buyer_category: str | None = None
    verification_doc_ref: str | None = None
    gst_or_license_no: str | None = None
    business_name: str | None = None
    address: str | None = None
    gst_number: str | None = None


class ListingCreateIn(BaseModel):
    crop_name: str = Field(min_length=2, max_length=80)
    crop_variety: str | None = None
    quantity: float = Field(gt=0)
    unit: str = "kg"
    quality_grade: str = "A"
    location: str = Field(min_length=2, max_length=160)
    harvest_date: date
    expected_price: float = Field(gt=0)
    min_acceptable_price: float = Field(gt=0)
    expires_days: int = Field(default=7, ge=1, le=60)
    description: str | None = None
    image_urls: list[str] = Field(default_factory=list)


class BidCreateIn(BaseModel):
    bid_price: float = Field(gt=0)
    requested_quantity: float | None = Field(default=None, gt=0)
    delivery_terms: str | None = None


class WalletTopupIn(BaseModel):
    amount: float = Field(gt=0, le=500000)
    idempotency_key: str = Field(min_length=4, max_length=80)
    note: str | None = None


class EquipmentCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    company_name: str = Field(min_length=2, max_length=120)
    category_name: str
    mrp: float = Field(gt=0)
    farmer_discount_pct: float = Field(default=5.0, ge=0, le=80)
    sponsored_deal_title: str | None = None
    sponsored_discount_pct: float = Field(default=0.0, ge=0, le=80)
    points_required: int = Field(default=0, ge=0)
    stock_qty: int = Field(default=20, ge=1)
    description: str | None = None
    image_url: str | None = None


class EquipmentOrderIn(BaseModel):
    product_id: int
    qty: int = Field(default=1, ge=1, le=100)
    redeem_deal: bool = False


class AgentChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    language: str = "kn"
    confirmed: bool = False


class AdminUserActionIn(BaseModel):
    is_verified: bool | None = None
    is_active: bool | None = None


class AdminRewardGrantIn(BaseModel):
    user_id: int
    points: int
    reason: str
    dedupe_key: str | None = None
