"""Marketplace listings, image uploads, live bidding, and transaction history endpoints."""
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..bidding import accept_bid, place_or_increase_bid, reject_or_cancel_bid
from ..models import (
    Bid, BidHistory, CropCategory, CropImage, CropListing, FarmerProfile,
    Transaction, User, get_db,
)
from ..notifications import hub
from ..rewards import award_points, points_balance
from ..schemas import BidCreateIn, ListingCreateIn
from ..security import current_user, require_roles, save_validated_image

router = APIRouter(prefix="/api", tags=["Marketplace & Bidding"])


def _listing_summary(db: Session, l: CropListing, include_bids: bool = False, viewer: User | None = None) -> dict:
    farmer = db.get(User, l.farmer_id)
    fp = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == l.farmer_id))
    imgs = db.scalars(select(CropImage.image_url).where(CropImage.listing_id == l.id)).all()
    highest_bid = db.scalar(
        select(func.max(Bid.bid_price)).where(Bid.listing_id == l.id, Bid.status.in_(["active", "accepted"]))
    )
    bid_count = int(db.scalar(
        select(func.count(Bid.id)).where(Bid.listing_id == l.id, Bid.status != "cancelled")
    ) or 0)

    payload = {
        "id": l.id,
        "farmer_id": l.farmer_id,
        # Do not expose sensitive farmer phone or email publicly
        "farmer_name": farmer.name if farmer else "Farmer",
        "farmer_district": fp.district if fp else None,
        "farmer_verified": bool(farmer.is_verified) if farmer else False,
        "crop_name": l.crop_name,
        "crop_variety": l.crop_variety,
        "quantity": l.quantity,
        "unit": l.unit,
        "quality_grade": l.quality_grade,
        "location": l.location,
        "harvest_date": l.harvest_date.isoformat(),
        "expected_price": l.expected_price,
        "min_acceptable_price": l.min_acceptable_price,
        "description": l.description,
        "status": l.status,
        "expires_at": l.expires_at.isoformat(),
        "created_at": l.created_at.isoformat(),
        "images": imgs or ["/assets/tomato-sample.svg"],
        "highest_bid": round(float(highest_bid), 2) if highest_bid is not None else None,
        "bid_count": bid_count,
    }

    if include_bids:
        bids = db.scalars(
            select(Bid).where(Bid.listing_id == l.id).order_by(Bid.bid_price.desc(), Bid.created_at.asc())
        ).all()
        can_see_buyer = viewer is not None and (viewer.id == l.farmer_id or viewer.role == "admin")
        payload["bids"] = [
            {
                "id": b.id,
                "bid_price": b.bid_price,
                "requested_quantity": b.requested_quantity,
                "delivery_terms": b.delivery_terms if can_see_buyer or (viewer and viewer.id == b.buyer_id) else None,
                "status": b.status,
                "buyer_name": (db.get(User, b.buyer_id).name if can_see_buyer else f"Buyer #{b.buyer_id}"),
                "is_mine": bool(viewer and viewer.id == b.buyer_id),
                "created_at": b.created_at.isoformat(),
            }
            for b in bids
        ]
    return payload


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    cats = db.scalars(select(CropCategory).order_by(CropCategory.id)).all()
    return [{"id": c.id, "name": c.name, "description": c.description, "default_unit": c.default_unit} for c in cats]


@router.get("/listings")
def browse_listings(
    crop: str | None = None,
    location: str | None = None,
    quality: str | None = None,
    min_qty: float | None = None,
    status: str = "open",
    sort: str = "newest",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
):
    stmt = select(CropListing)
    if status != "all":
        stmt = stmt.where(CropListing.status == status)
    if crop:
        stmt = stmt.where(CropListing.crop_name.ilike(f"%{crop.strip()}%"))
    if location:
        stmt = stmt.where(CropListing.location.ilike(f"%{location.strip()}%"))
    if quality:
        stmt = stmt.where(CropListing.quality_grade == quality.strip().upper())
    if min_qty is not None:
        stmt = stmt.where(CropListing.quantity >= min_qty)

    if sort == "price_asc":
        stmt = stmt.order_by(CropListing.min_acceptable_price.asc())
    elif sort == "price_desc":
        stmt = stmt.order_by(CropListing.min_acceptable_price.desc())
    elif sort == "qty_desc":
        stmt = stmt.order_by(CropListing.quantity.desc())
    else:
        stmt = stmt.order_by(CropListing.id.desc())

    rows = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return [_listing_summary(db, l) for l in rows]


@router.get("/listings/mine")
def my_farmer_dashboard(user: User = Depends(require_roles("farmer", "admin")), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(CropListing).where(CropListing.farmer_id == user.id).order_by(CropListing.id.desc())
    ).all()
    items = [_listing_summary(db, l, include_bids=True, viewer=user) for l in rows]
    active_count = sum(1 for l in rows if l.status == "open")
    total_bids = sum(i["bid_count"] for i in items)
    highest_avail = max((i["highest_bid"] or 0.0 for i in items if i["status"] == "open"), default=0.0)
    completed_tx = int(db.scalar(select(func.count(Transaction.id)).where(Transaction.farmer_id == user.id)) or 0)
    return {
        "stats": {
            "total_listings": len(items),
            "active_listings": active_count,
            "total_bids_received": total_bids,
            "highest_available_bid": highest_avail,
            "completed_transactions": completed_tx,
            "available_reward_points": points_balance(db, user.id),
        },
        "listings": items,
    }


@router.post("/listings")
async def create_listing(
    body: ListingCreateIn,
    user: User = Depends(require_roles("farmer", "admin")),
    db: Session = Depends(get_db),
):
    if body.expected_price < body.min_acceptable_price:
        raise HTTPException(status_code=400, detail="Expected price should be >= minimum acceptable price")

    cat = db.scalar(select(CropCategory).where(CropCategory.name.ilike(body.crop_name.strip())))
    listing = CropListing(
        farmer_id=user.id,
        category_id=cat.id if cat else None,
        crop_name=body.crop_name.strip().title(),
        crop_variety=body.crop_variety,
        quantity=body.quantity,
        unit=body.unit,
        quality_grade=body.quality_grade.upper(),
        location=body.location.strip(),
        harvest_date=body.harvest_date,
        expected_price=body.expected_price,
        min_acceptable_price=body.min_acceptable_price,
        description=body.description,
        status="open",
        expires_at=datetime.now(timezone.utc) + timedelta(days=body.expires_days),
    )
    db.add(listing)
    db.flush()
    for url in body.image_urls[:5]:
        if url.strip():
            db.add(CropImage(listing_id=listing.id, image_url=url.strip()))
    award_points(db, user.id, 10, f"Listed {listing.crop_name} on AgriConnect", dedupe_key=f"listing-{listing.id}")
    db.commit()

    summary = _listing_summary(db, listing, include_bids=True, viewer=user)
    await hub.broadcast("listing_created", {"listing_id": listing.id, "crop_name": listing.crop_name})
    return summary


@router.post("/listings/{listing_id}/images")
async def upload_listing_images(
    listing_id: int,
    files: list[UploadFile] = File(...),
    user: User = Depends(require_roles("farmer", "admin")),
    db: Session = Depends(get_db),
):
    listing = db.get(CropListing, listing_id)
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found")
    if listing.farmer_id != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized to edit this listing")
    urls: list[str] = []
    for f in files[:5]:
        url = await save_validated_image(f, subdir="crops")
        db.add(CropImage(listing_id=listing.id, image_url=url))
        urls.append(url)
    db.commit()
    return {"listing_id": listing.id, "uploaded_urls": urls}


@router.get("/listings/{listing_id}")
def get_listing_detail(
    listing_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    listing = db.get(CropListing, listing_id)
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found")
    return _listing_summary(db, listing, include_bids=True, viewer=user)


@router.post("/listings/{listing_id}/bids")
async def submit_bid(
    listing_id: int,
    body: BidCreateIn,
    user: User = Depends(require_roles("buyer", "admin")),
    db: Session = Depends(get_db),
):
    res = place_or_increase_bid(
        db,
        listing_id=listing_id,
        buyer=user,
        bid_price=body.bid_price,
        requested_quantity=body.requested_quantity,
        delivery_terms=body.delivery_terms,
    )
    await hub.broadcast("bid_updated", res)
    return res


@router.get("/bids/mine")
def my_bids(user: User = Depends(require_roles("buyer", "admin")), db: Session = Depends(get_db)):
    bids = db.scalars(select(Bid).where(Bid.buyer_id == user.id).order_by(Bid.id.desc())).all()
    out = []
    for b in bids:
        l = db.get(CropListing, b.listing_id)
        hi = db.scalar(select(func.max(Bid.bid_price)).where(Bid.listing_id == b.listing_id, Bid.status == "active"))
        out.append({
            "id": b.id,
            "listing_id": b.listing_id,
            "crop_name": l.crop_name if l else "Crop",
            "location": l.location if l else "",
            "listing_status": l.status if l else "closed",
            "bid_price": b.bid_price,
            "highest_bid": hi,
            "requested_quantity": b.requested_quantity,
            "delivery_terms": b.delivery_terms,
            "status": b.status,
            "created_at": b.created_at.isoformat(),
        })
    return out


@router.get("/listings/{listing_id}/bid-history")
def listing_bid_history(listing_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(BidHistory).where(BidHistory.listing_id == listing_id).order_by(BidHistory.id.desc()).limit(30)
    ).all()
    return [
        {"id": r.id, "action": r.action, "price": r.price, "created_at": r.created_at.isoformat()}
        for r in rows
    ]


@router.post("/bids/{bid_id}/accept")
async def accept_bid_endpoint(
    bid_id: int,
    user: User = Depends(require_roles("farmer", "admin")),
    db: Session = Depends(get_db),
):
    res = accept_bid(db, bid_id=bid_id, farmer=user)
    await hub.broadcast("listing_closed", res["transaction"])
    return res


@router.post("/bids/{bid_id}/reject")
async def reject_bid_endpoint(
    bid_id: int,
    user: User = Depends(require_roles("farmer", "admin")),
    db: Session = Depends(get_db),
):
    res = reject_or_cancel_bid(db, bid_id=bid_id, actor=user, cancel_by_buyer=False)
    await hub.broadcast("bid_updated", res)
    return res


@router.post("/bids/{bid_id}/cancel")
async def cancel_bid_endpoint(
    bid_id: int,
    user: User = Depends(require_roles("buyer", "admin")),
    db: Session = Depends(get_db),
):
    res = reject_or_cancel_bid(db, bid_id=bid_id, actor=user, cancel_by_buyer=True)
    await hub.broadcast("bid_updated", res)
    return res


@router.get("/transactions/mine")
def my_transactions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Transaction)
        .where((Transaction.farmer_id == user.id) | (Transaction.buyer_id == user.id))
        .order_by(Transaction.id.desc())
    ).all()
    out = []
    for t in rows:
        l = db.get(CropListing, t.listing_id)
        f_user = db.get(User, t.farmer_id)
        b_user = db.get(User, t.buyer_id)
        out.append({
            "id": t.id,
            "listing_id": t.listing_id,
            "crop_name": l.crop_name if l else "Crop",
            "farmer_name": f_user.name if f_user else "Farmer",
            "buyer_name": b_user.name if b_user else "Buyer",
            "quantity": t.quantity,
            "agreed_price": t.agreed_price,
            "total_amount": t.total_amount,
            "payment_method": t.payment_method,
            "status": t.status,
            "created_at": t.created_at.isoformat(),
        })
    return out
