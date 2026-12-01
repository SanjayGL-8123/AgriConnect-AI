"""Race-safe stock-market-style live bidding engine and transaction settlement."""
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..models import Bid, BidHistory, CropListing, Transaction, User
from ..notifications import create_notification
from ..rewards import award_points
from ..wallet import record_wallet_entry, wallet_summary


def _ensure_not_expired(listing: CropListing) -> None:
    exp = listing.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp <= datetime.now(timezone.utc) and listing.status == "open":
        listing.status = "expired"


def place_or_increase_bid(
    db: Session,
    listing_id: int,
    buyer: User,
    bid_price: float,
    requested_quantity: float | None = None,
    delivery_terms: str | None = None,
) -> dict:
    # Lock listing row inside transaction (SELECT ... FOR UPDATE on PostgreSQL)
    listing = db.scalar(select(CropListing).where(CropListing.id == listing_id).with_for_update())
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found")

    _ensure_not_expired(listing)
    if listing.status != "open":
        db.commit()
        raise HTTPException(status_code=400, detail=f"Listing is {listing.status} and no longer accepting bids")

    qty = float(requested_quantity if requested_quantity is not None else listing.quantity)
    if qty <= 0 or qty > listing.quantity:
        raise HTTPException(status_code=400, detail=f"Requested quantity must be between 1 and {listing.quantity} {listing.unit}")

    if bid_price < listing.min_acceptable_price:
        raise HTTPException(
            status_code=400,
            detail=f"Bid must be at least minimum acceptable price ₹{listing.min_acceptable_price:.2f}/{listing.unit}",
        )

    current_highest = float(db.scalar(
        select(func.coalesce(func.max(Bid.bid_price), 0.0))
        .where(Bid.listing_id == listing_id, Bid.status == "active")
    ) or 0.0)
    if current_highest > 0 and bid_price <= current_highest:
        raise HTTPException(
            status_code=400,
            detail=f"Competitive bid must exceed current highest bid ₹{current_highest:.2f}/{listing.unit}",
        )

    # Check prepaid wallet available funds (when buyer uses wallet or holds live bids)
    w_info = wallet_summary(db, buyer.id)
    # Exclude buyer's previous active bid on this same listing if they are increasing it
    prior_active = db.scalar(
        select(Bid).where(Bid.listing_id == listing_id, Bid.buyer_id == buyer.id, Bid.status == "active")
    )
    prior_hold = (prior_active.bid_price * prior_active.requested_quantity) if prior_active else 0.0
    required_total = round(bid_price * qty, 2)
    if w_info["available"] + prior_hold < required_total:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient available wallet funds (need ₹{required_total:,.2f}, available ₹{w_info['available'] + prior_hold:,.2f}). Top up in Wallet.",
        )

    # Mark other active bids as outbid and notify previous leading buyers
    other_active = db.scalars(
        select(Bid).where(Bid.listing_id == listing_id, Bid.status == "active", Bid.buyer_id != buyer.id)
    ).all()
    for ob in other_active:
        ob.status = "outbid"
        create_notification(
            db,
            ob.buyer_id,
            "bid_outbid",
            f"Outbid on {listing.crop_name}",
            f"A higher bid of ₹{bid_price:.2f}/{listing.unit} was placed on listing #{listing.id}.",
        )

    if prior_active:
        prior_active.bid_price = round(bid_price, 2)
        prior_active.requested_quantity = qty
        prior_active.delivery_terms = delivery_terms or prior_active.delivery_terms
        bid_obj = prior_active
        action = "increased"
    else:
        bid_obj = Bid(
            listing_id=listing_id,
            buyer_id=buyer.id,
            bid_price=round(bid_price, 2),
            requested_quantity=qty,
            delivery_terms=delivery_terms,
            status="active",
        )
        db.add(bid_obj)
        db.flush()
        action = "placed"

    db.add(BidHistory(
        bid_id=bid_obj.id,
        listing_id=listing_id,
        buyer_id=buyer.id,
        action=action,
        price=round(bid_price, 2),
    ))
    create_notification(
        db,
        listing.farmer_id,
        "bid_new",
        f"New bid on {listing.crop_name}",
        f"{buyer.name} {action} a bid of ₹{bid_price:.2f}/{listing.unit} (total ₹{required_total:,.2f}).",
    )
    db.commit()

    active_count = int(db.scalar(
        select(func.count(Bid.id)).where(Bid.listing_id == listing_id, Bid.status.in_(["active", "outbid"]))
    ) or 0)
    return {
        "bid_id": bid_obj.id,
        "listing_id": listing_id,
        "highest_bid": bid_obj.bid_price,
        "bid_count": active_count,
        "status": bid_obj.status,
    }


def accept_bid(db: Session, bid_id: int, farmer: User) -> dict:
    bid = db.scalar(select(Bid).where(Bid.id == bid_id).with_for_update())
    if not bid:
        raise HTTPException(status_code=404, detail="Bid not found")

    listing = db.scalar(select(CropListing).where(CropListing.id == bid.listing_id).with_for_update())
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found")
    if listing.farmer_id != farmer.id and farmer.role != "admin":
        raise HTTPException(status_code=403, detail="Only the listing farmer can accept this bid")
    if listing.status != "open":
        raise HTTPException(status_code=409, detail="Listing is already closed")
    if bid.status not in ("active", "outbid"):
        raise HTTPException(status_code=400, detail=f"Cannot accept a bid in status '{bid.status}'")

    total_amount = round(bid.bid_price * bid.requested_quantity, 2)
    # Debit buyer wallet atomically inside the same DB transaction
    record_wallet_entry(
        db,
        user_id=bid.buyer_id,
        kind="bid_settlement",
        signed_amount=-total_amount,
        reference_id=f"LISTING-{listing.id}-BID-{bid.id}",
        note=f"Settlement for {listing.crop_name} ({bid.requested_quantity} {listing.unit} @ ₹{bid.bid_price})",
    )

    bid.status = "accepted"
    listing.status = "closed"

    other_bids = db.scalars(
        select(Bid).where(Bid.listing_id == listing.id, Bid.id != bid.id, Bid.status.in_(["active", "outbid"]))
    ).all()
    for ob in other_bids:
        ob.status = "rejected"
        create_notification(
            db,
            ob.buyer_id,
            "bid_rejected",
            f"Listing #{listing.id} closed",
            f"Farmer accepted another offer for {listing.crop_name}. Held funds are released.",
        )

    tx = Transaction(
        listing_id=listing.id,
        bid_id=bid.id,
        farmer_id=listing.farmer_id,
        buyer_id=bid.buyer_id,
        quantity=bid.requested_quantity,
        agreed_price=bid.bid_price,
        total_amount=total_amount,
        payment_method="wallet",
        status="completed",
    )
    db.add(tx)
    db.add(BidHistory(bid_id=bid.id, listing_id=listing.id, buyer_id=bid.buyer_id, action="accepted", price=bid.bid_price))

    # Loyalty points: 10 base + 1 per ₹500 (capped 100 per sale), deduplicated by transaction
    points_earned = min(100, max(10, 10 + int(total_amount // 500)))
    award_points(
        db,
        user_id=listing.farmer_id,
        points=points_earned,
        reason=f"Completed direct sale of {listing.crop_name} (Listing #{listing.id})",
        dedupe_key=f"sale-listing-{listing.id}",
    )

    create_notification(
        db,
        bid.buyer_id,
        "bid_accepted",
        f"Bid accepted for {listing.crop_name}!",
        f"Your bid of ₹{bid.bid_price:.2f}/{listing.unit} was accepted. Total ₹{total_amount:,.2f} settled.",
    )
    create_notification(
        db,
        listing.farmer_id,
        "reward_points",
        f"Earned +{points_earned} reward points",
        f"Direct sale completed for {listing.crop_name}. Earned +{points_earned} loyalty points.",
    )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Listing was already settled concurrently") from exc

    return {
        "transaction": {
            "id": tx.id,
            "listing_id": tx.listing_id,
            "bid_id": tx.bid_id,
            "crop_name": listing.crop_name,
            "quantity": tx.quantity,
            "agreed_price": tx.agreed_price,
            "total_amount": tx.total_amount,
            "status": tx.status,
        },
        "points_earned": points_earned,
    }


def reject_or_cancel_bid(db: Session, bid_id: int, actor: User, cancel_by_buyer: bool = False) -> dict:
    bid = db.scalar(select(Bid).where(Bid.id == bid_id).with_for_update())
    if not bid:
        raise HTTPException(status_code=404, detail="Bid not found")
    listing = db.get(CropListing, bid.listing_id)
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found")

    if cancel_by_buyer:
        if bid.buyer_id != actor.id:
            raise HTTPException(status_code=403, detail="Only the bidding buyer can cancel this bid")
        if bid.status not in ("active", "outbid"):
            raise HTTPException(status_code=400, detail="Only pending bids can be cancelled")
        bid.status = "cancelled"
        action = "cancelled"
    else:
        if listing.farmer_id != actor.id and actor.role != "admin":
            raise HTTPException(status_code=403, detail="Only the farmer can reject bids on this listing")
        if bid.status not in ("active", "outbid"):
            raise HTTPException(status_code=400, detail="Bid is not active")
        bid.status = "rejected"
        action = "rejected"
        create_notification(
            db,
            bid.buyer_id,
            "bid_rejected",
            f"Bid rejected on {listing.crop_name}",
            f"Your bid of ₹{bid.bid_price:.2f}/{listing.unit} was rejected by the farmer.",
        )

    db.add(BidHistory(bid_id=bid.id, listing_id=listing.id, buyer_id=bid.buyer_id, action=action, price=bid.bid_price))
    db.commit()
    return {"bid_id": bid.id, "listing_id": listing.id, "status": bid.status}
