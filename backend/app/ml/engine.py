"""ML Market Intelligence: CSV dataset ingestion, Scikit-learn vs XGBoost comparison, and market recommendations."""
from datetime import date, timedelta
import io
import math
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import get_settings
from ..models import MarketLocation, MarketPrice, MLPrediction

settings = get_settings()
MODEL_DIR = settings.BASE_DIR / "ml_models" / "saved_models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 1)


def ingest_market_csv(db: Session, csv_text: str, default_source: str = "Uploaded CSV") -> dict:
    """Validate, deduplicate, normalize, and store Agmarknet/data.gov.in/eNAM style CSV rows."""
    df = pd.read_csv(io.StringIO(csv_text))
    required = {"crop_name", "market_name", "state", "price_per_kg", "price_date"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required CSV columns: {', '.join(sorted(missing))}")

    df = df.dropna(subset=["crop_name", "market_name", "price_per_kg", "price_date"]).copy()
    df["crop_name"] = df["crop_name"].astype(str).str.strip().str.title()
    df["market_name"] = df["market_name"].astype(str).str.strip()
    df["state"] = df["state"].astype(str).str.strip()
    df["category_name"] = df.get("category_name", pd.Series(["Other"] * len(df))).fillna("Other").astype(str)
    df["demand_index"] = pd.to_numeric(df.get("demand_index", 100.0), errors="coerce").fillna(100.0)
    df["price_per_kg"] = pd.to_numeric(df["price_per_kg"], errors="coerce")
    df = df[df["price_per_kg"] > 0]
    df["price_date"] = pd.to_datetime(df["price_date"], errors="coerce").dt.date
    df = df.dropna(subset=["price_date"])
    df["source_name"] = df.get("source_name", pd.Series([default_source] * len(df))).fillna(default_source).astype(str)
    df = df.drop_duplicates(subset=["crop_name", "market_name", "price_date", "source_name"])

    inserted = 0
    for row in df.itertuples(index=False):
        exists = db.scalar(
            select(MarketPrice.id).where(
                MarketPrice.crop_name == row.crop_name,
                MarketPrice.market_name == row.market_name,
                MarketPrice.price_date == row.price_date,
                MarketPrice.source_name == row.source_name,
            )
        )
        if exists:
            continue
        is_syn = "synthetic" in str(row.source_name).lower()
        db.add(MarketPrice(
            crop_name=row.crop_name,
            category_name=str(row.category_name),
            market_name=row.market_name,
            state=row.state,
            price_per_kg=round(float(row.price_per_kg), 2),
            demand_index=round(float(row.demand_index), 1),
            price_date=row.price_date,
            source_name=str(row.source_name),
            is_synthetic=is_syn,
        ))
        inserted += 1
    db.commit()
    return {"rows_processed": len(df), "rows_inserted": inserted}


def _build_features(series_df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    df = series_df.sort_values("price_date").reset_index(drop=True)
    df["day_idx"] = np.arange(len(df), dtype=float)
    df["dow"] = pd.to_datetime(df["price_date"]).dt.day_of_week.astype(float)
    df["lag_1"] = df["price_per_kg"].shift(1).bfill()
    df["roll_7"] = df["price_per_kg"].rolling(7, min_periods=1).mean()
    X = df[["day_idx", "dow", "lag_1", "roll_7"]].to_numpy(dtype=float)
    y_price = df["price_per_kg"].to_numpy(dtype=float)
    y_demand = df["demand_index"].to_numpy(dtype=float)
    return X, y_price, y_demand


def analyze_crop_market(db: Session, crop_name: str, farmer_lat: float = 13.9299, farmer_lng: float = 75.5681, horizon_days: int = 14) -> dict:
    """Compare baseline Ridge vs RandomForest vs XGBoost, evaluate MAE/RMSE/R2, forecast prices & rank markets."""
    rows = db.scalars(
        select(MarketPrice)
        .where(MarketPrice.crop_name.ilike(crop_name))
        .order_by(MarketPrice.price_date.asc())
    ).all()
    if not rows:
        return {"crop": crop_name, "found": False}

    raw_df = pd.DataFrame([
        {
            "market_name": r.market_name,
            "state": r.state,
            "price_per_kg": r.price_per_kg,
            "demand_index": r.demand_index,
            "price_date": r.price_date,
            "source_name": r.source_name,
            "is_synthetic": r.is_synthetic,
        }
        for r in rows
    ])
    daily = raw_df.groupby("price_date", as_index=False).agg(
        price_per_kg=("price_per_kg", "mean"),
        demand_index=("demand_index", "mean"),
    ).sort_values("price_date")

    X, y, y_dem = _build_features(daily)
    split = max(5, int(len(X) * 0.8))
    X_train, X_test = X[:split], X[split:]
    y_train, y_test = y[:split], y[split:]
    if len(X_test) < 2:
        X_train, X_test, y_train, y_test = X, X, y, y

    candidates: dict[str, object] = {
        "Ridge Baseline": Ridge(alpha=1.0),
        "RandomForestRegressor": RandomForestRegressor(n_estimators=60, random_state=42),
    }
    try:
        from xgboost import XGBRegressor
        candidates["XGBRegressor"] = XGBRegressor(
            n_estimators=80, max_depth=3, learning_rate=0.08, random_state=42, verbosity=0
        )
    except Exception:
        pass

    metrics: list[dict] = []
    best_name, best_model, best_rmse = None, None, float("inf")
    for name, mdl in candidates.items():
        mdl.fit(X_train, y_train)
        preds = mdl.predict(X_test)
        mae = float(mean_absolute_error(y_test, preds))
        rmse = float(np.sqrt(mean_squared_error(y_test, preds)))
        r2 = float(r2_score(y_test, preds)) if len(y_test) > 1 and np.std(y_test) > 1e-9 else 0.0
        metrics.append({
            "model": name,
            "mae": round(mae, 3),
            "rmse": round(rmse, 3),
            "r2": round(r2, 3),
        })
        if rmse < best_rmse:
            best_rmse = rmse
            best_name = name
            best_model = mdl

    # Refit winning model on full series and persist artifact
    best_model.fit(X, y)
    demand_model = Ridge(alpha=1.0).fit(X, y_dem)
    artifact_path = MODEL_DIR / f"{crop_name.lower().replace(' ', '_')}_price_model.joblib"
    joblib.dump({"model": best_model, "model_name": best_name, "metrics": metrics}, artifact_path)

    # Iterative multi-day forecast
    last_date: date = daily["price_date"].iloc[-1]
    last_price = float(y[-1])
    recent_prices = list(y[-7:])
    forecast_points: list[dict] = []
    for step in range(1, horizon_days + 1):
        f_date = last_date + timedelta(days=step)
        day_idx = float(len(y) - 1 + step)
        dow = float(f_date.weekday())
        lag_1 = recent_prices[-1]
        roll_7 = float(np.mean(recent_prices[-7:]))
        feat = np.array([[day_idx, dow, lag_1, roll_7]], dtype=float)
        pred_p = max(1.0, float(best_model.predict(feat)[0]))
        pred_d = max(10.0, float(demand_model.predict(feat)[0]))
        recent_prices.append(pred_p)
        forecast_points.append({
            "date": f_date.isoformat(),
            "predicted_price": round(pred_p, 2),
            "predicted_demand": round(pred_d, 1),
        })

    # Latest per-market prices & transportation-aware ranking
    latest_rows = raw_df.sort_values("price_date").groupby("market_name", as_index=False).last()
    locs = {loc.market_name: loc for loc in db.scalars(select(MarketLocation)).all()}
    markets_ranked: list[dict] = []
    for r in latest_rows.itertuples(index=False):
        loc = locs.get(r.market_name)
        dist_km = _haversine_km(farmer_lat, farmer_lng, loc.latitude, loc.longitude) if loc else 120.0
        # Simple transport deduction ~ ₹0.02/kg per km to rank net farmer realization
        net_score = round(float(r.price_per_kg) - dist_km * 0.015 + (float(r.demand_index) - 100.0) * 0.03, 2)
        markets_ranked.append({
            "market_name": r.market_name,
            "state": r.state,
            "price_per_kg": round(float(r.price_per_kg), 2),
            "demand_index": round(float(r.demand_index), 1),
            "distance_km": dist_km,
            "latitude": loc.latitude if loc else None,
            "longitude": loc.longitude if loc else None,
            "recommendation_score": net_score,
            "price_date": r.price_date.isoformat(),
            "source_name": r.source_name,
            "is_synthetic": bool(r.is_synthetic),
        })
    markets_ranked.sort(key=lambda m: m["recommendation_score"], reverse=True)

    end_price = forecast_points[-1]["predicted_price"]
    change_pct = round((end_price - last_price) / last_price * 100.0, 1) if last_price else 0.0
    trend = "rising" if change_pct > 2.0 else "falling" if change_pct < -2.0 else "steady"
    best_mkt = markets_ranked[0]
    sources_used = sorted(set(raw_df["source_name"].tolist()))
    has_synthetic = bool(raw_df["is_synthetic"].any())

    best_metric = next(m for m in metrics if m["model"] == best_name)
    confidence_note = (
        f"Forecast generated on {date.today().isoformat()} for {horizon_days} days using {best_name} "
        f"(RMSE ₹{best_metric['rmse']}/kg). Includes synthetic demo data; weather, arrivals, and mandi policy "
        "can cause actual prices to differ. Not a guaranteed future price."
        if has_synthetic
        else f"Forecast generated on {date.today().isoformat()} for {horizon_days} days using {best_name} "
        f"(RMSE ₹{best_metric['rmse']}/kg). Market volatility applies; not a guaranteed future price."
    )

    # Persist latest forecast summary row
    db.add(MLPrediction(
        crop_name=rows[0].crop_name,
        market_name=best_mkt["market_name"],
        model_name=best_name,
        forecast_date=date.today(),
        horizon_days=horizon_days,
        predicted_price=end_price,
        predicted_demand=forecast_points[-1]["predicted_demand"],
        mae=best_metric["mae"],
        rmse=best_metric["rmse"],
        r2_score=best_metric["r2"],
        dataset_source=", ".join(sources_used),
        confidence_note=confidence_note[:255],
    ))
    db.commit()

    return {
        "crop": rows[0].crop_name,
        "found": True,
        "prediction_date": date.today().isoformat(),
        "forecast_horizon_days": horizon_days,
        "dataset_sources": sources_used,
        "contains_synthetic_data": has_synthetic,
        "confidence_note": confidence_note,
        "winning_model": best_name,
        "model_comparison": metrics,
        "current_avg_price": round(last_price, 2),
        "forecast_end_price": end_price,
        "forecast_change_pct": change_pct,
        "trend": trend,
        "best_market": best_mkt,
        "markets": markets_ranked,
        "history": [
            {"date": r.price_date.isoformat(), "price": round(float(r.price_per_kg), 2), "demand": round(float(r.demand_index), 1)}
            for r in daily.itertuples(index=False)
        ],
        "forecast": forecast_points,
    }
