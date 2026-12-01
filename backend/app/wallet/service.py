"""Prepaid buyer wallet service with immutable ledger and idempotency keys."""
import uuid
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..models import Bid, Payment, Wallet, WalletTransaction


def get_or_create_wallet(db: Session, user_id: int) -> Wallet:
    w = db.scalar(select(Wallet).where(Wallet.user_id == user_id))
    if not w:
        w = Wallet(user_id=user_id, currency="INR", low_balance_threshold=1000.0)
        db.add(w)
        db.flush()
    return w


def wallet_summary(db: Session, user_id: int) -> dict:
    w = get_or_create_wallet(db, user_id)
    balance = float(db.scalar(
        select(func.coalesce(func.sum(WalletTransaction.amount), 0.0))
        .where(WalletTransaction.wallet_id == w.id)
    ) or 0.0)
    held = float(db.scalar(
        select(func.coalesce(func.sum(Bid.bid_price * Bid.requested_quantity), 0.0))
        .where(Bid.buyer_id == user_id, Bid.status == "active")
    ) or 0.0)
    available = round(max(0.0, balance - held), 2)
    ledger = db.scalars(
        select(WalletTransaction)
        .where(WalletTransaction.wallet_id == w.id)
        .order_by(WalletTransaction.id.desc())
        .limit(30)
    ).all()
    return {
        "wallet_id": w.id,
        "currency": w.currency,
        "balance": round(balance, 2),
        "held": round(held, 2),
        "available": available,
        "low_balance": available < w.low_balance_threshold,
        "threshold": w.low_balance_threshold,
        "is_simulated": True,
        "ledger": [
            {
                "id": row.id,
                "kind": row.kind,
                "amount": row.amount,
                "balance_after": row.balance_after,
                "reference_id": row.reference_id,
                "note": row.note,
                "created_at": row.created_at.isoformat(),
            }
            for row in ledger
        ],
    }


def sandbox_topup(
    db: Session,
    user_id: int,
    amount: float,
    idempotency_key: str,
    note: str | None = None,
) -> dict:
    existing = db.scalar(select(Payment).where(Payment.idempotency_key == idempotency_key))
    if existing:
        if existing.user_id != user_id:
            raise HTTPException(status_code=409, detail="Idempotency key belongs to another user")
        summary = wallet_summary(db, user_id)
        return {"receipt": existing.receipt_code, "duplicate_prevented": True, **summary}

    w = get_or_create_wallet(db, user_id)
    current_bal = float(db.scalar(
        select(func.coalesce(func.sum(WalletTransaction.amount), 0.0))
        .where(WalletTransaction.wallet_id == w.id)
    ) or 0.0)
    new_bal = round(current_bal + amount, 2)
    receipt = f"SBX-{uuid.uuid4().hex[:10].upper()}"

    db.add(Payment(
        user_id=user_id,
        amount=amount,
        purpose="wallet_topup",
        gateway="sandbox",
        idempotency_key=idempotency_key,
        receipt_code=receipt,
        status="verified",
        is_simulated=True,
    ))
    db.add(WalletTransaction(
        wallet_id=w.id,
        user_id=user_id,
        kind="topup",
        amount=round(amount, 2),
        balance_after=new_bal,
        reference_id=receipt,
        idempotency_key=idempotency_key,
        note=note or "Simulated sandbox top-up (academic demo)",
    ))
    db.flush()
    summary = wallet_summary(db, user_id)
    return {"receipt": receipt, "duplicate_prevented": False, **summary}


def record_wallet_entry(
    db: Session,
    user_id: int,
    kind: str,
    signed_amount: float,
    reference_id: str,
    note: str,
) -> WalletTransaction:
    w = get_or_create_wallet(db, user_id)
    current_bal = float(db.scalar(
        select(func.coalesce(func.sum(WalletTransaction.amount), 0.0))
        .where(WalletTransaction.wallet_id == w.id)
    ) or 0.0)
    new_bal = round(current_bal + signed_amount, 2)
    if new_bal < -1e-6:
        raise HTTPException(status_code=400, detail="Insufficient wallet balance for this settlement")
    tx = WalletTransaction(
        wallet_id=w.id,
        user_id=user_id,
        kind=kind,
        amount=round(signed_amount, 2),
        balance_after=max(0.0, new_bal),
        reference_id=reference_id,
        note=note,
    )
    db.add(tx)
    return tx
