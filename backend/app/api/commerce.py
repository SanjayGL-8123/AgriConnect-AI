"""Wallet, Farmer Rewards, Equipment Marketplace, and Notification endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import (
    EquipmentCategory, EquipmentOrder, EquipmentProduct, Notification, User, get_db,
)
from ..notifications import create_notification
from ..rewards import award_points, points_balance, reward_history
from ..schemas import EquipmentCreateIn, EquipmentOrderIn, WalletTopupIn
from ..security import current_user, require_roles
from ..wallet import record_wallet_entry, sandbox_topup, wallet_summary

router = APIRouter(prefix="/api", tags=["Wallet, Rewards & Equipment"])


@router.get("/wallet")
def get_wallet(user: User = Depends(require_roles("buyer", "admin")), db: Session = Depends(get_db)):
    return wallet_summary(db, user.id)


@router.post("/wallet/topup")
def topup_wallet(
    body: WalletTopupIn,
    user: User = Depends(require_roles("buyer", "admin")),
    db: Session = Depends(get_db),
):
    res = sandbox_topup(db, user.id, body.amount, body.idempotency_key, body.note)
    create_notification(
        db, user.id, "payment_confirm",
        "Sandbox wallet top-up confirmed",
        f"Added ₹{body.amount:,.2f} (Receipt {res['receipt']}). Simulated demonstration funds.",
    )
    db.commit()
    return res


@router.get("/rewards")
def get_rewards(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return reward_history(db, user.id)


@router.get("/equipment/categories")
def equipment_categories(db: Session = Depends(get_db)):
    cats = db.scalars(select(EquipmentCategory).order_by(EquipmentCategory.id)).all()
    return [{"id": c.id, "name": c.name, "description": c.description} for c in cats]


@router.get("/equipment")
def list_equipment(category: str | None = None, db: Session = Depends(get_db)):
    stmt = select(EquipmentProduct).where(EquipmentProduct.is_active.is_(True))
    if category:
        stmt = stmt.where(EquipmentProduct.category_name.ilike(f"%{category.strip()}%"))
    prods = db.scalars(stmt.order_by(EquipmentProduct.id)).all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "company_name": p.company_name,
            "category_name": p.category_name,
            "mrp": p.mrp,
            "farmer_discount_pct": p.farmer_discount_pct,
            "sponsored_deal_title": p.sponsored_deal_title,
            "sponsored_discount_pct": p.sponsored_discount_pct,
            "points_required": p.points_required,
            "stock_qty": p.stock_qty,
            "image_url": p.image_url or "/assets/equipment-sprayer.svg",
            "description": p.description,
            "is_demo_inventory": p.is_demo_inventory,
        }
        for p in prods
    ]


@router.post("/equipment")
def create_equipment(
    body: EquipmentCreateIn,
    user: User = Depends(require_roles("equipment_seller", "company_partner", "admin")),
    db: Session = Depends(get_db),
):
    cat = db.scalar(select(EquipmentCategory).where(EquipmentCategory.name.ilike(body.category_name.strip())))
    prod = EquipmentProduct(
        seller_id=user.id,
        category_id=cat.id if cat else None,
        name=body.name.strip(),
        company_name=body.company_name.strip(),
        category_name=body.category_name.strip(),
        mrp=body.mrp,
        farmer_discount_pct=body.farmer_discount_pct,
        sponsored_deal_title=body.sponsored_deal_title,
        sponsored_discount_pct=body.sponsored_discount_pct,
        points_required=body.points_required,
        stock_qty=body.stock_qty,
        description=body.description,
        image_url=body.image_url or "/assets/equipment-sprayer.svg",
        is_demo_inventory=True,
    )
    db.add(prod)
    db.commit()
    return {"id": prod.id, "name": prod.name, "mrp": prod.mrp}


@router.post("/equipment/orders")
def place_equipment_order(
    body: EquipmentOrderIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    prod = db.scalar(select(EquipmentProduct).where(EquipmentProduct.id == body.product_id).with_for_update())
    if not prod or not prod.is_active:
        raise HTTPException(status_code=404, detail="Equipment product not found")
    if prod.stock_qty < body.qty:
        raise HTTPException(status_code=400, detail="Insufficient stock available")

    gross = round(prod.mrp * body.qty, 2)
    farmer_disc = round(gross * (prod.farmer_discount_pct / 100.0), 2) if user.role == "farmer" else 0.0
    deal_disc = 0.0
    pts_used = 0
    if body.redeem_deal and prod.points_required > 0:
        avail_pts = points_balance(db, user.id)
        if avail_pts < prod.points_required:
            raise HTTPException(status_code=400, detail=f"Need {prod.points_required} reward points (you have {avail_pts})")
        pts_used = prod.points_required
        deal_disc = round(gross * (prod.sponsored_discount_pct / 100.0), 2)
        award_points(db, user.id, -pts_used, f"Redeemed deal on {prod.name}")

    total = round(max(0.0, gross - farmer_disc - deal_disc), 2)
    if user.role == "buyer":
        w = wallet_summary(db, user.id)
        if w["available"] >= total:
            record_wallet_entry(db, user.id, "equipment_purchase", -total, f"EQ-{prod.id}", f"Purchased {prod.name} x{body.qty}")

    prod.stock_qty -= body.qty
    order = EquipmentOrder(
        buyer_user_id=user.id,
        product_id=prod.id,
        qty=body.qty,
        unit_price=prod.mrp,
        farmer_discount=farmer_disc,
        deal_discount=deal_disc,
        points_used=pts_used,
        total_amount=total,
        status="placed",
    )
    db.add(order)
    create_notification(
        db, user.id, "equipment_order",
        f"Equipment order placed: {prod.name}",
        f"Order for {body.qty}x {prod.name} placed. Total ₹{total:,.2f}.",
    )
    db.commit()
    return {
        "order_id": order.id,
        "product_name": prod.name,
        "qty": order.qty,
        "farmer_discount": farmer_disc,
        "deal_discount": deal_disc,
        "points_used": pts_used,
        "total_amount": total,
        "status": order.status,
    }


@router.get("/equipment/orders/mine")
def my_equipment_orders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(EquipmentOrder).where(EquipmentOrder.buyer_user_id == user.id).order_by(EquipmentOrder.id.desc())
    ).all()
    out = []
    for o in rows:
        p = db.get(EquipmentProduct, o.product_id)
        out.append({
            "id": o.id,
            "product_name": p.name if p else "Equipment",
            "qty": o.qty,
            "farmer_discount": o.farmer_discount,
            "deal_discount": o.deal_discount,
            "points_used": o.points_used,
            "total_amount": o.total_amount,
            "status": o.status,
            "created_at": o.created_at.isoformat(),
        })
    return out


@router.get("/notifications")
def my_notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(25)
    ).all()
    return [
        {
            "id": n.id,
            "kind": n.kind,
            "title": n.title,
            "message": n.message,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat(),
        }
        for n in rows
    ]


@router.post("/notifications/read-all")
def mark_notifications_read(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False))).all()
    for n in rows:
        n.is_read = True
    db.commit()
    return {"ok": True}
