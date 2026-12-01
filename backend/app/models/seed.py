"""Idempotent database initialization and demonstration seed data."""
from datetime import date, datetime, timedelta, timezone
import math
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..security.auth import hash_password
from .database import Base, engine
from .entities import (
    Bid, BidHistory, BuyerProfile, CompanyPartner, CropCategory, CropImage,
    CropListing, EquipmentCategory, EquipmentProduct, FarmerProfile,
    MarketLocation, MarketPrice, Notification, RewardAccount,
    RewardTransaction, SellerProfile, User, Wallet, WalletTransaction,
)

CROP_CATEGORIES = [
    ("Rice", "Paddy and milled rice varieties", "kg"),
    ("Wheat", "Bread and durum wheat grains", "kg"),
    ("Tomato", "Fresh field and hybrid tomatoes", "kg"),
    ("Onion", "Red and white storage onions", "kg"),
    ("Cotton", "Raw kapasiya and lint cotton", "kg"),
    ("Sugarcane", "Mill-grade sugarcane stalks", "ton"),
    ("Maize", "Yellow and white feed maize", "kg"),
    ("Pulses", "Tur, moong, urad and Bengal gram", "kg"),
    ("Vegetables", "Leafy and seasonal vegetables", "kg"),
    ("Fruits", "Banana, mango, pomegranate and citrus", "kg"),
    ("Spices", "Chilli, turmeric, pepper and cardamom", "kg"),
    ("Other agricultural products", "Ragi, millets, oilseeds and flowers", "kg"),
]

EQUIPMENT_CATEGORIES = [
    "Agricultural tools", "Seeds", "Fertilizers", "Irrigation equipment",
    "Farming machinery", "Sprayers", "Harvesting equipment", "Other farming essentials",
]

MARKET_LOCATIONS = [
    ("Shivamogga APMC", "Shivamogga", "Karnataka", 13.9299, 75.5681),
    ("Bengaluru Yeshwanthpur APMC", "Bengaluru", "Karnataka", 13.0285, 77.5409),
    ("Kolar Tomato Mandi", "Kolar", "Karnataka", 13.1362, 78.1291),
    ("Hubballi Amargol APMC", "Dharwad", "Karnataka", 15.3911, 75.0849),
    ("Mysuru Bandipalya APMC", "Mysuru", "Karnataka", 12.2646, 76.6476),
    ("Belagavi APMC", "Belagavi", "Karnataka", 15.8497, 74.4977),
    ("Davangere APMC", "Davangere", "Karnataka", 14.4644, 75.9218),
    ("Lasalgaon Onion Mandi", "Nashik", "Maharashtra", 20.1419, 74.2397),
    ("Azadpur Mandi", "New Delhi", "Delhi", 28.7072, 77.1770),
    ("Guntur Chilli Yard", "Guntur", "Andhra Pradesh", 16.3067, 80.4365),
]


def init_and_seed(db: Session) -> None:
    """Create schema tables if missing and insert demo data when database is empty."""
    Base.metadata.create_all(bind=engine)
    existing = db.scalar(select(func.count(User.id)))
    if existing and existing > 0:
        return

    demo_pw = hash_password("AgriConnect@2026")
    now = datetime.now(timezone.utc)

    # 1. Users for all 5 roles
    farmer1 = User(phone="9876500001", email="ramesh.farmer@agriconnect.local", name="Ramesh Gowda",
                   role="farmer", password_hash=demo_pw, preferred_language="kn", is_verified=True, phone_verified=True)
    farmer2 = User(phone="9876500002", email="lakshmi.farmer@agriconnect.local", name="Lakshmi Devi",
                   role="farmer", password_hash=demo_pw, preferred_language="kn", is_verified=True, phone_verified=True)
    buyer1 = User(phone="9876500101", email="procurement@kaverifresh.local", name="Kaveri Fresh Mart",
                  role="buyer", password_hash=demo_pw, preferred_language="kn", is_verified=True, phone_verified=True)
    buyer2 = User(phone="9876500102", email="orders@deccanagro.local", name="Deccan Agro Wholesalers",
                  role="buyer", password_hash=demo_pw, preferred_language="en", is_verified=True, phone_verified=True)
    seller1 = User(phone="9876500201", email="sales@malnadtools.local", name="Malnad Agri Tools",
                   role="equipment_seller", password_hash=demo_pw, preferred_language="kn", is_verified=True, phone_verified=True)
    partner1 = User(phone="9876500301", email="partner@sahayadriinputs.local", name="Sahyadri Crop Inputs",
                    role="company_partner", password_hash=demo_pw, preferred_language="en", is_verified=True, phone_verified=True)
    admin1 = User(phone="9000000000", email="admin@agriconnect.local", name="Platform Admin",
                  role="admin", password_hash=demo_pw, preferred_language="en", is_verified=True, phone_verified=True)

    db.add_all([farmer1, farmer2, buyer1, buyer2, seller1, partner1, admin1])
    db.flush()

    db.add_all([
        FarmerProfile(user_id=farmer1.id, village="Sagara", district="Shivamogga", state="Karnataka",
                      pin_code="577401", primary_crops="Tomato, Maize, Rice", land_area_acres=4.5,
                      farming_type="Integrated", profile_completion_pct=100),
        FarmerProfile(user_id=farmer2.id, village="Kolar", district="Kolar", state="Karnataka",
                      pin_code="563101", primary_crops="Tomato, Onion, Ragi", land_area_acres=3.0,
                      farming_type="Organic", profile_completion_pct=90),
        BuyerProfile(user_id=buyer1.id, company_name="Kaveri Fresh Mart Pvt Ltd",
                     business_address="Yeshwanthpur APMC Yard, Bengaluru", buyer_category="Retailer",
                     verification_doc_ref="FSSAI-KA-2026-101", gst_or_license_no="29AABCK1234F1Z5"),
        BuyerProfile(user_id=buyer2.id, company_name="Deccan Agro Wholesalers",
                     business_address="Amargol Market, Hubballi", buyer_category="Wholesaler",
                     verification_doc_ref="APMC-HUB-8842", gst_or_license_no="29AABCD5678G1Z9"),
        SellerProfile(user_id=seller1.id, business_name="Malnad Agri Tools & Irrigation",
                      address="BH Road, Shivamogga", gst_number="29AABCM9988H1Z1"),
    ])

    partner_org = CompanyPartner(user_id=partner1.id, company_name="Sahyadri Crop Inputs",
                                 description="Sponsored seed & drip-irrigation partner for verified farmers",
                                 contact_email="partner@sahayadriinputs.local")
    db.add(partner_org)
    db.flush()

    # 2. Wallets & initial sandbox balances for buyers
    for buyer, bal in [(buyer1, 120000.0), (buyer2, 120000.0)]:
        w = Wallet(user_id=buyer.id, currency="INR", low_balance_threshold=2000.0)
        db.add(w)
        db.flush()
        db.add(WalletTransaction(
            wallet_id=w.id, user_id=buyer.id, kind="topup", amount=bal, balance_after=bal,
            reference_id=f"DEMO-INIT-{buyer.id}", idempotency_key=f"seed-wallet-{buyer.id}",
            note="Initial sandbox wallet balance (simulated demonstration funds)",
        ))

    # 3. Reward accounts for farmers
    for farmer, pts in [(farmer1, 140), (farmer2, 80)]:
        ra = RewardAccount(user_id=farmer.id)
        db.add(ra)
        db.flush()
        db.add(RewardTransaction(
            account_id=ra.id, user_id=farmer.id, points=pts,
            reason="Profile completion & active crop listings bonus",
            dedupe_key=f"seed-reward-{farmer.id}",
        ))

    # 4. Categories & Market Locations
    cat_objs = {}
    for name, desc, unit in CROP_CATEGORIES:
        c = CropCategory(name=name, description=desc, default_unit=unit)
        db.add(c)
        cat_objs[name] = c

    eq_cats = {}
    for name in EQUIPMENT_CATEGORIES:
        ec = EquipmentCategory(name=name, description=f"Demo inventory for {name}")
        db.add(ec)
        eq_cats[name] = ec

    for m_name, dist, state, lat, lng in MARKET_LOCATIONS:
        db.add(MarketLocation(market_name=m_name, district=dist, state=state, latitude=lat, longitude=lng))
    db.flush()

    # 5. Sample Crop Listings & Live Bids
    l1 = CropListing(
        farmer_id=farmer1.id, category_id=cat_objs["Tomato"].id, crop_name="Tomato",
        crop_variety="Nandi Hybrid", quantity=800.0, unit="kg", quality_grade="A",
        location="Shivamogga, Karnataka", harvest_date=date.today() - timedelta(days=1),
        expected_price=32.0, min_acceptable_price=24.0,
        description="Freshly harvested Grade-A hybrid tomatoes sorted in crates.",
        status="open", expires_at=now + timedelta(days=7),
    )
    l2 = CropListing(
        farmer_id=farmer1.id, category_id=cat_objs["Rice"].id, crop_name="Rice",
        crop_variety="Sona Masoori", quantity=1500.0, unit="kg", quality_grade="A",
        location="Sagara, Shivamogga", harvest_date=date.today() - timedelta(days=3),
        expected_price=52.0, min_acceptable_price=44.0,
        description="Dry moisture-tested Sona Masoori paddy.",
        status="open", expires_at=now + timedelta(days=10),
    )
    l3 = CropListing(
        farmer_id=farmer2.id, category_id=cat_objs["Onion"].id, crop_name="Onion",
        crop_variety="Nashik Red", quantity=1000.0, unit="kg", quality_grade="A",
        location="Kolar, Karnataka", harvest_date=date.today() - timedelta(days=2),
        expected_price=36.0, min_acceptable_price=28.0,
        description="Cured red storage onions ready for dispatch.",
        status="open", expires_at=now + timedelta(days=8),
    )
    db.add_all([l1, l2, l3])
    db.flush()

    db.add_all([
        CropImage(listing_id=l1.id, image_url="/assets/tomato-sample.svg"),
        CropImage(listing_id=l2.id, image_url="/assets/rice-sample.svg"),
        CropImage(listing_id=l3.id, image_url="/assets/onion-sample.svg"),
    ])

    b1 = Bid(listing_id=l1.id, buyer_id=buyer1.id, bid_price=27.5, requested_quantity=800.0,
             delivery_terms="Farm-gate pickup within 24h", status="outbid")
    b2 = Bid(listing_id=l1.id, buyer_id=buyer2.id, bid_price=29.0, requested_quantity=800.0,
             delivery_terms="APMC Hubballi delivery", status="active")
    b3 = Bid(listing_id=l2.id, buyer_id=buyer1.id, bid_price=46.0, requested_quantity=1500.0,
             delivery_terms="Direct transport arranged", status="active")
    db.add_all([b1, b2, b3])
    db.flush()

    db.add_all([
        BidHistory(bid_id=b1.id, listing_id=l1.id, buyer_id=buyer1.id, action="placed", price=27.5),
        BidHistory(bid_id=b2.id, listing_id=l1.id, buyer_id=buyer2.id, action="placed", price=29.0),
        BidHistory(bid_id=b3.id, listing_id=l2.id, buyer_id=buyer1.id, action="placed", price=46.0),
    ])

    # 6. Equipment Products (clearly flagged is_demo_inventory=True)
    db.add_all([
        EquipmentProduct(
            seller_id=seller1.id, partner_id=partner_org.id, category_id=eq_cats["Sprayers"].id,
            name="16L Battery Knapsack Sprayer", company_name="Malnad Agri Tools",
            category_name="Sprayers", mrp=3200.0, farmer_discount_pct=5.0,
            sponsored_deal_title="Sahyadri 15% Farmer Grant", sponsored_discount_pct=15.0,
            points_required=50, stock_qty=25, image_url="/assets/equipment-sprayer.svg",
            description="Rechargeable lithium battery sprayer with brass nozzles (Demo Inventory).",
        ),
        EquipmentProduct(
            seller_id=seller1.id, partner_id=partner_org.id, category_id=eq_cats["Irrigation equipment"].id,
            name="Drip Irrigation Kit (1 Acre)", company_name="Sahyadri Crop Inputs",
            category_name="Irrigation equipment", mrp=14500.0, farmer_discount_pct=5.0,
            sponsored_deal_title="Water-Saver 12% Subsidy", sponsored_discount_pct=12.0,
            points_required=100, stock_qty=12, image_url="/assets/equipment-drip.svg",
            description="Inline 16mm drip lateral kit with venture injector (Demo Inventory).",
        ),
        EquipmentProduct(
            seller_id=seller1.id, partner_id=partner_org.id, category_id=eq_cats["Seeds"].id,
            name="Hybrid Tomato Seed Pack (100g)", company_name="Sahyadri Crop Inputs",
            category_name="Seeds", mrp=950.0, farmer_discount_pct=5.0,
            sponsored_deal_title="Seed Loyalty 20% Off", sponsored_discount_pct=20.0,
            points_required=40, stock_qty=60, image_url="/assets/equipment-seeds.svg",
            description="High-yield disease-tolerant hybrid tomato seeds (Demo Inventory).",
        ),
        EquipmentProduct(
            seller_id=seller1.id, category_id=eq_cats["Agricultural tools"].id,
            name="Digital Soil Moisture & pH Meter", company_name="Malnad Agri Tools",
            category_name="Agricultural tools", mrp=1650.0, farmer_discount_pct=5.0,
            sponsored_deal_title=None, sponsored_discount_pct=0.0,
            points_required=0, stock_qty=30, image_url="/assets/equipment-meter.svg",
            description="Instant 3-in-1 soil pH, moisture and light tester (Demo Inventory).",
        ),
    ])

    # 7. Synthetic Market Prices (60 days across crops and markets, clearly marked is_synthetic=True)
    crop_specs = [
        ("Tomato", "Vegetables", 26.0, 2.8, 0.12),
        ("Onion", "Vegetables", 31.0, 2.2, 0.08),
        ("Rice", "Rice", 48.0, 1.4, 0.05),
        ("Wheat", "Wheat", 30.0, 1.1, 0.04),
        ("Cotton", "Cotton", 68.0, 2.5, 0.09),
        ("Maize", "Maize", 23.0, 1.0, 0.06),
        ("Chilli", "Spices", 145.0, 6.0, 0.18),
    ]
    markets_subset = [
        ("Shivamogga APMC", "Karnataka", 1.00),
        ("Bengaluru Yeshwanthpur APMC", "Karnataka", 1.08),
        ("Kolar Tomato Mandi", "Karnataka", 0.96),
        ("Hubballi Amargol APMC", "Karnataka", 1.03),
        ("Mysuru Bandipalya APMC", "Karnataka", 1.01),
    ]
    start_day = date.today() - timedelta(days=59)
    price_rows: list[MarketPrice] = []
    for crop_name, cat_name, base_p, amp, slope in crop_specs:
        for m_idx, (m_name, state, mult) in enumerate(markets_subset):
            for d_idx in range(60):
                dt = start_day + timedelta(days=d_idx)
                seasonal = math.sin((d_idx + m_idx * 3) / 6.5) * amp
                price = round(max(5.0, (base_p + slope * d_idx + seasonal) * mult), 2)
                demand = round(95.0 + math.cos((d_idx + m_idx) / 5.0) * 15.0 + d_idx * 0.15, 1)
                price_rows.append(MarketPrice(
                    crop_name=crop_name, category_name=cat_name, market_name=m_name,
                    state=state, price_per_kg=price, demand_index=demand,
                    price_date=dt, source_name="Synthetic Dev Dataset", is_synthetic=True,
                ))
    db.add_all(price_rows)

    db.add(Notification(
        user_id=farmer1.id, kind="bid_new", title="New competitive bid on Tomato",
        message="Deccan Agro Wholesalers placed ₹29.00/kg on your Tomato listing.",
    ))
    db.commit()
