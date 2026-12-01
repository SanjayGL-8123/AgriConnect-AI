"""Reproducible ML training and evaluation script for AgriConnect AI."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.ml import analyze_crop_market  # noqa: E402
from backend.app.models import SessionLocal  # noqa: E402
from backend.app.models.seed import init_and_seed  # noqa: E402


def main() -> None:
    db = SessionLocal()
    try:
        init_and_seed(db)
        crops = ["Tomato", "Onion", "Rice", "Wheat", "Cotton", "Maize", "Chilli"]
        report = {}
        for crop in crops:
            res = analyze_crop_market(db, crop)
            if res.get("found"):
                report[crop] = {
                    "winning_model": res["winning_model"],
                    "comparison": res["model_comparison"],
                    "forecast_change_pct": res["forecast_change_pct"],
                    "best_market": res["best_market"]["market_name"],
                }
        out_path = ROOT / "ml_models" / "evaluation" / "metrics_report.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Saved evaluation report to {out_path}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
