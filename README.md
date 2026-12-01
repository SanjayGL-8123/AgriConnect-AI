# AgriConnect AI

**Intelligent Farmer-to-Market Direct Trading and Live Bidding Platform**

AgriConnect AI connects farmers directly with buyers, wholesalers, retailers, agricultural equipment sellers, and company partners through a race-safe stock-market-style bidding engine, ML market intelligence, a 7-agent LangGraph multilingual assistant, and an integrated rewards & equipment marketplace.

---

## Architecture Overview

- **Frontend (`frontend/`)**: Responsive HTML5 + CSS3 + Bootstrap 5 + Vanilla ES Modules + Chart.js + Leaflet.js (OpenStreetMap). Supports desktop, tablet, and mobile browsers with dark theme toggle and 22 scheduled Indian languages (Kannada `kn` default).
- **Backend (`backend/app/`)**: FastAPI + Pydantic v2 + SQLAlchemy 2.x + WebSockets (`/ws/live`) + bcrypt + JWT access/refresh rotation.
- **Database**: SQLite (`sqlite:///./agriconnect.db`) by default for zero-friction local development, and PostgreSQL 16 + Redis 7 via `docker-compose.yml` for production deployments.
- **ML Market Intelligence (`backend/app/ml/`, `ml_models/`)**: Scikit-learn (`Ridge`, `RandomForestRegressor`) & `XGBRegressor` comparison evaluated with MAE, RMSE, and R², plus transportation-distance-aware APMC mandi recommendations and CSV ingestion (`datasets/sample/agmarknet_sample.csv`).
- **Agentic AI & Voice (`backend/app/agents/`)**: 7-agent LangGraph orchestrator (Farmer Support, Market Intelligence, Bidding Assistant, Crop Advisory, Rewards, Equipment Recommendation, and Orchestrator) + configurable Bhashini / Whisper / Browser Web Speech adapters.

---

## Quick Start (Local Development — SQLite)

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy environment template (optional; defaults to SQLite + Demo Mode)
Copy-Item .env.example .env

# 4. Run the FastAPI server (serves both APIs and Frontend on http://localhost:8000)
uvicorn backend.app.main:app --reload
```

Open **http://localhost:8000** in your browser (interactive OpenAPI docs at **http://localhost:8000/docs**).

### Demo Credentials (Development Mode)
- **Demo OTP**: Dynamically auto-generated 6-digit OTP per request (5-minute expiry, single-use) | **Demo Password**: `AgriConnect@2026`
- **Farmer**: `9876500001` (Ramesh Gowda)
- **Buyers**: `9876500101` (Kaveri Fresh Mart), `9876500102` (Deccan Agro Wholesalers)
- **Equipment Seller**: `9876500201`
- **Company Partner**: `9876500301`
- **Admin**: `9000000000`

---

## Production / Docker Startup (PostgreSQL 16 + Redis 7)

```bash
docker compose up --build -d
```

---

## Running Automated Tests & ML Training

```powershell
# Run automated pytest suite
.\.venv\Scripts\pytest.exe backend\tests\test_agriconnect.py -v

# Run reproducible ML training & evaluation report
.\.venv\Scripts\python.exe ml_models\training\train_models.py
```

---

## Dataset Attribution & Disclaimers
- Sample market prices bundled in seed data are **synthetic demonstration series** (`is_synthetic = true`).
- Real government mandi prices can be ingested via `/api/market/ingest-csv` using CSV exports from **Agmarknet**, **data.gov.in**, or **eNAM**.
- ML forecasts always include prediction date, horizon, dataset source, and confidence limitations—never presented as guaranteed future prices.
- Reward points are platform loyalty credits for equipment/input discounts, never cash or loans.
- Buyer prepaid wallet uses sandbox simulated funds (`is_simulated = true`) for academic demonstration.
# AgriConnect-AI
# AgriConnect-AI
