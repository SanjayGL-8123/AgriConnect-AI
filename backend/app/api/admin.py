"""Admin dashboard analytics, user verification/suspension, refunds, and audit logs."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..models import (
    AgentExecutionLog, AuditLog, Bid, CropListing, EquipmentProduct,
    RewardTransaction, Transaction, User, WalletTransaction, get_db,
)
from ..notifications import create_notification
from ..rewards import award_points
from ..schemas import AdminRewardGrantIn, AdminUserActionIn
from ..security import require_roles, write_audit_log
from ..wallet import record_wallet_entry

router = APIRouter(prefix="/api/admin", tags=["Admin"])


@router.get("/overview")
def admin_overview(user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    return {
        "total_farmers": int(db.scalar(select(func.count(User.id)).where(User.role == "farmer")) or 0),
        "total_buyers": int(db.scalar(select(func.count(User.id)).where(User.role == "buyer")) or 0),
        "active_listings": int(db.scalar(select(func.count(CropListing.id)).where(CropListing.status == "open")) or 0),
        "active_bids": int(db.scalar(select(func.count(Bid.id)).where(Bid.status == "active")) or 0),
        "completed_transactions": int(db.scalar(select(func.count(Transaction.id)).where(Transaction.status == "completed")) or 0),
        "gmv_total": round(float(db.scalar(select(func.coalesce(func.sum(Transaction.total_amount), 0.0))) or 0.0), 2),
        "reward_points_issued": int(db.scalar(select(func.coalesce(func.sum(RewardTransaction.points), 0)).where(RewardTransaction.points > 0)) or 0),
        "equipment_products": int(db.scalar(select(func.count(EquipmentProduct.id))) or 0),
        "wallet_topups_total": round(float(db.scalar(select(func.coalesce(func.sum(WalletTransaction.amount), 0.0)).where(WalletTransaction.kind == "topup")) or 0.0), 2),
    }


@router.get("/users")
def admin_users(user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).order_by(User.id.desc())).all()
    return [
        {
            "id": u.id,
            "name": u.name,
            "phone": u.phone,
            "email": u.email,
            "role": u.role,
            "preferred_language": u.preferred_language,
            "is_verified": u.is_verified,
            "is_active": u.is_active,
            "created_at": u.created_at.isoformat(),
        }
        for u in rows
    ]


@router.patch("/users/{target_user_id}")
def admin_update_user(
    target_user_id: int,
    body: AdminUserActionIn,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    target = db.get(User, target_user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if body.is_verified is not None:
        target.is_verified = body.is_verified
    if body.is_active is not None:
        target.is_active = body.is_active
    write_audit_log(
        db, user.id, "admin_user_update", "user", target.id,
        f"is_verified={target.is_verified}, is_active={target.is_active}",
    )
    db.commit()
    return {"id": target.id, "is_verified": target.is_verified, "is_active": target.is_active}


@router.get("/transactions")
def admin_transactions(user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Transaction).order_by(Transaction.id.desc())).all()
    return [
        {
            "id": t.id,
            "listing_id": t.listing_id,
            "farmer_id": t.farmer_id,
            "buyer_id": t.buyer_id,
            "quantity": t.quantity,
            "agreed_price": t.agreed_price,
            "total_amount": t.total_amount,
            "status": t.status,
            "created_at": t.created_at.isoformat(),
        }
        for t in rows
    ]


@router.post("/transactions/{tx_id}/refund")
def admin_refund_transaction(
    tx_id: int,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    tx = db.scalar(select(Transaction).where(Transaction.id == tx_id).with_for_update())
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if tx.status == "refunded":
        raise HTTPException(status_code=409, detail="Transaction already refunded")
    tx.status = "refunded"
    record_wallet_entry(
        db,
        user_id=tx.buyer_id,
        kind="refund",
        signed_amount=tx.total_amount,
        reference_id=f"REFUND-TX-{tx.id}",
        note=f"Admin refund for transaction #{tx.id}",
    )
    create_notification(
        db, tx.buyer_id, "refund_status",
        f"Refund processed for transaction #{tx.id}",
        f"₹{tx.total_amount:,.2f} credited back to your prepaid wallet.",
    )
    write_audit_log(db, user.id, "transaction_refunded", "transaction", tx.id, f"amount={tx.total_amount}")
    db.commit()
    return {"id": tx.id, "status": tx.status, "refunded_amount": tx.total_amount}


@router.post("/rewards/grant")
def admin_grant_reward(
    body: AdminRewardGrantIn,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    ok = award_points(db, body.user_id, body.points, body.reason, dedupe_key=body.dedupe_key)
    write_audit_log(db, user.id, "admin_reward_grant", "user", body.user_id, f"points={body.points}, ok={ok}")
    db.commit()
    return {"granted": ok}


@router.get("/audit-logs")
def admin_audit_logs(user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(50)).all()
    return [
        {
            "id": a.id,
            "actor_user_id": a.actor_user_id,
            "action": a.action,
            "target_type": a.target_type,
            "target_id": a.target_id,
            "details": a.details,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.get("/agent-logs")
def admin_agent_logs(user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    rows = db.scalars(select(AgentExecutionLog).order_by(AgentExecutionLog.id.desc()).limit(50)).all()
    return [
        {
            "id": l.id,
            "user_id": l.user_id,
            "intent": l.orchestrator_intent,
            "selected_agent": l.selected_agent,
            "tools_called": l.tools_called,
            "latency_ms": l.latency_ms,
            "status": l.status,
            "created_at": l.created_at.isoformat(),
        }
        for l in rows
    ]
