"""Farmer loyalty points engine with ledger and anti-duplication."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..models import RewardAccount, RewardTransaction


def get_or_create_reward_account(db: Session, user_id: int) -> RewardAccount:
    acct = db.scalar(select(RewardAccount).where(RewardAccount.user_id == user_id))
    if not acct:
        acct = RewardAccount(user_id=user_id)
        db.add(acct)
        db.flush()
    return acct


def points_balance(db: Session, user_id: int) -> int:
    now = datetime.now(timezone.utc)
    # Include non-expired positive credits and all debits
    total = db.scalar(
        select(func.coalesce(func.sum(RewardTransaction.points), 0))
        .where(
            RewardTransaction.user_id == user_id,
            (RewardTransaction.expires_at.is_(None)) | (RewardTransaction.expires_at > now) | (RewardTransaction.points < 0),
        )
    )
    return max(0, int(total or 0))


def award_points(
    db: Session,
    user_id: int,
    points: int,
    reason: str,
    dedupe_key: str | None = None,
    expires_days: int | None = 365,
) -> bool:
    """Credit or debit loyalty points; returns False if skipped due to duplicate dedupe_key."""
    if dedupe_key:
        exists = db.scalar(
            select(RewardTransaction.id)
            .where(RewardTransaction.user_id == user_id, RewardTransaction.dedupe_key == dedupe_key)
        )
        if exists:
            return False

    acct = get_or_create_reward_account(db, user_id)
    exp = datetime.now(timezone.utc) + timedelta(days=expires_days) if (expires_days and points > 0) else None
    db.add(RewardTransaction(
        account_id=acct.id,
        user_id=user_id,
        points=points,
        reason=reason,
        dedupe_key=dedupe_key,
        expires_at=exp,
    ))
    return True


def reward_history(db: Session, user_id: int) -> dict:
    bal = points_balance(db, user_id)
    rows = db.scalars(
        select(RewardTransaction)
        .where(RewardTransaction.user_id == user_id)
        .order_by(RewardTransaction.id.desc())
        .limit(40)
    ).all()
    return {
        "points": bal,
        "disclaimer": "Reward points are platform loyalty credits for agricultural input discounts, not cash or loans.",
        "history": [
            {
                "id": r.id,
                "points": r.points,
                "reason": r.reason,
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }
