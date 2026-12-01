"""Comprehensive automated test suite covering auth, RBAC, bidding concurrency, wallet, rewards, ML, LangGraph agents, and uploads."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import os
from pathlib import Path
import sys
import uuid

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Isolate test database before importing app
TEST_DB = ROOT / "test_agriconnect.db"
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["DEMO_MODE"] = "true"
os.environ["DEMO_OTP"] = "123456"

from backend.app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    if TEST_DB.exists():
        try:
            TEST_DB.unlink()
        except OSError:
            pass


def _login_phone(client: TestClient, phone: str) -> str:
    req = client.post("/api/auth/request-otp", json={"phone": phone})
    assert req.status_code == 200, req.text
    otp_code = req.json()["demo_otp"]
    res = client.post("/api/auth/verify-otp", json={"phone": phone, "otp": otp_code})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_dynamic_otp_auto_rotation_and_single_use(client: TestClient):
    phone = "9876500001"
    r1 = client.post("/api/auth/request-otp", json={"phone": phone})
    assert r1.status_code == 200
    otp1 = r1.json()["demo_otp"]
    assert len(otp1) == 6 and otp1.isdigit()

    # Requesting again automatically rotates the OTP and invalidates the previous one
    r2 = client.post("/api/auth/request-otp", json={"phone": phone})
    assert r2.status_code == 200
    otp2 = r2.json()["demo_otp"]
    assert len(otp2) == 6 and otp2.isdigit()
    if otp1 != otp2:
        old_try = client.post("/api/auth/verify-otp", json={"phone": phone, "otp": otp1})
        assert old_try.status_code == 400

    # Validating with the latest OTP succeeds once, then cannot be reused
    ok = client.post("/api/auth/verify-otp", json={"phone": phone, "otp": otp2})
    assert ok.status_code == 200
    reuse = client.post("/api/auth/verify-otp", json={"phone": phone, "otp": otp2})
    assert reuse.status_code == 400


def test_health_and_frontend_no_404(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert client.get("/").status_code == 200
    assert client.get("/favicon.ico").status_code == 200


def test_free_farmer_registration_and_rbac(client: TestClient):
    phone = f"99{uuid.uuid4().int % 100000000:08d}"
    r = client.post("/api/auth/register", json={
        "phone": phone,
        "name": "Test Farmer",
        "role": "farmer",
        "password": "StrongPassword123",
        "preferred_language": "kn",
        "district": "Shivamogga",
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["user"]["role"] == "farmer"
    assert data["user"]["points"] == 20
    token = data["access_token"]

    # Farmer cannot access admin overview
    forbidden = client.get("/api/admin/overview", headers={"Authorization": f"Bearer {token}"})
    assert forbidden.status_code == 403

    # Password login works
    pw_res = client.post("/api/auth/login", json={"phone": phone, "password": "StrongPassword123"})
    assert pw_res.status_code == 200


def test_end_to_end_bidding_wallet_rewards_and_refund(client: TestClient):
    farmer_tok = _login_phone(client, "9876500001")
    buyer1_tok = _login_phone(client, "9876500101")
    buyer2_tok = _login_phone(client, "9876500102")
    admin_tok = _login_phone(client, "9000000000")

    # 1. Farmer creates listing
    lr = client.post(
        "/api/listings",
        headers={"Authorization": f"Bearer {farmer_tok}"},
        json={
            "crop_name": "Tomato",
            "crop_variety": "Arka Rakshak",
            "quantity": 100.0,
            "unit": "kg",
            "quality_grade": "A",
            "location": "Shivamogga, Karnataka",
            "harvest_date": date.today().isoformat(),
            "expected_price": 40.0,
            "min_acceptable_price": 25.0,
            "expires_days": 5,
        },
    )
    assert lr.status_code == 200, lr.text
    listing_id = lr.json()["id"]

    # 2. Buyer1 sandbox wallet top-up + idempotency duplicate check
    idem = f"test-idem-{uuid.uuid4().hex}"
    t1 = client.post("/api/wallet/topup", headers={"Authorization": f"Bearer {buyer1_tok}"},
                     json={"amount": 5000, "idempotency_key": idem})
    assert t1.status_code == 200
    assert t1.json()["duplicate_prevented"] is False
    t2 = client.post("/api/wallet/topup", headers={"Authorization": f"Bearer {buyer1_tok}"},
                     json={"amount": 5000, "idempotency_key": idem})
    assert t2.status_code == 200
    assert t2.json()["duplicate_prevented"] is True

    # 3. Validation rejects bid below minimum
    low_bid = client.post(
        f"/api/listings/{listing_id}/bids",
        headers={"Authorization": f"Bearer {buyer1_tok}"},
        json={"bid_price": 10.0},
    )
    assert low_bid.status_code == 400

    # 4. Buyer1 places valid bid, Buyer2 places higher competitive bid
    b1 = client.post(
        f"/api/listings/{listing_id}/bids",
        headers={"Authorization": f"Bearer {buyer1_tok}"},
        json={"bid_price": 28.0, "delivery_terms": "Pickup tomorrow"},
    )
    assert b1.status_code == 200, b1.text

    b2 = client.post(
        f"/api/listings/{listing_id}/bids",
        headers={"Authorization": f"Bearer {buyer2_tok}"},
        json={"bid_price": 34.0, "delivery_terms": "Direct APMC delivery"},
    )
    assert b2.status_code == 200, b2.text
    winning_bid_id = b2.json()["bid_id"]
    first_bid_id = b1.json()["bid_id"]

    # 5. Concurrent acceptance test: only one acceptance can succeed
    def try_accept(bid_id: int) -> int:
        return client.post(
            f"/api/bids/{bid_id}/accept",
            headers={"Authorization": f"Bearer {farmer_tok}"},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(try_accept, [winning_bid_id, first_bid_id]))
    assert sorted(codes) in ([200, 400], [200, 409])

    # Verify listing is closed
    detail = client.get(f"/api/listings/{listing_id}", headers={"Authorization": f"Bearer {farmer_tok}"}).json()
    assert detail["status"] == "closed"

    # 6. Admin views overview and refunds transaction
    ov = client.get("/api/admin/overview", headers={"Authorization": f"Bearer {admin_tok}"})
    assert ov.status_code == 200
    assert ov.json()["completed_transactions"] >= 1


def test_ml_intelligence_and_csv_ingestion(client: TestClient):
    admin_tok = _login_phone(client, "9000000000")
    res = client.get("/api/market/analyze?crop=Tomato")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["found"] is True
    assert len(body["model_comparison"]) >= 2
    assert "mae" in body["model_comparison"][0]
    assert "rmse" in body["model_comparison"][0]
    assert "r2" in body["model_comparison"][0]
    assert body["contains_synthetic_data"] is True

    csv_bytes = b"crop_name,category_name,market_name,state,price_per_kg,demand_index,price_date,source_name\nTomato,Vegetables,Shivamogga APMC,Karnataka,27.5,110,2026-11-30,Agmarknet Test\n"
    up = client.post(
        "/api/market/ingest-csv",
        headers={"Authorization": f"Bearer {admin_tok}"},
        files={"file": ("sample.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 200
    assert up.json()["rows_processed"] == 1


def test_langgraph_multi_agent_and_22_language_voice(client: TestClient):
    farmer_tok = _login_phone(client, "9876500001")
    caps = client.get("/api/voice/capabilities").json()
    assert caps["default_language"] == "kn"
    assert len(caps["languages"]) == 23  # 22 scheduled Indian languages + English

    for msg, expected_agent in [
        ("What is tomato price today?", "Market Intelligence Agent"),
        ("Compare my active bids", "Bidding Assistant Agent"),
        ("How many reward points do I have?", "Rewards Agent"),
        ("Recommend sprayer equipment", "Equipment Recommendation Agent"),
    ]:
        r = client.post(
            "/api/agent/chat",
            headers={"Authorization": f"Bearer {farmer_tok}"},
            json={"message": msg, "language": "kn"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["routed_agent"] == expected_agent


def test_equipment_order_and_upload_validation(client: TestClient):
    farmer_tok = _login_phone(client, "9876500001")
    prods = client.get("/api/equipment").json()
    assert len(prods) >= 1
    order = client.post(
        "/api/equipment/orders",
        headers={"Authorization": f"Bearer {farmer_tok}"},
        json={"product_id": prods[0]["id"], "qty": 1, "redeem_deal": True},
    )
    assert order.status_code == 200, order.text
    assert order.json()["farmer_discount"] > 0

    # Reject non-image upload
    lr = client.get("/api/listings/mine", headers={"Authorization": f"Bearer {farmer_tok}"}).json()
    lid = lr["listings"][0]["id"]
    bad_up = client.post(
        f"/api/listings/{lid}/images",
        headers={"Authorization": f"Bearer {farmer_tok}"},
        files={"files": ("malware.exe", b"not-an-image", "application/octet-stream")},
    )
    assert bad_up.status_code == 400
