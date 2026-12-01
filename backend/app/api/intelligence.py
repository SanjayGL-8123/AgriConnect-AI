"""ML Market Intelligence, Dataset CSV Ingestion, LangGraph Agent, and Multilingual Voice endpoints."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..agents import run_multi_agent, transcribe_audio_adapter, voice_capabilities
from ..ml import analyze_crop_market, ingest_market_csv
from ..models import AgentExecutionLog, Conversation, MarketLocation, MarketPrice, User, get_db
from ..schemas import AgentChatIn
from ..security import current_user, require_roles

router = APIRouter(prefix="/api", tags=["Market Intelligence, AI & Voice"])


@router.get("/market/crops")
def market_crops(db: Session = Depends(get_db)):
    return db.scalars(select(MarketPrice.crop_name).distinct().order_by(MarketPrice.crop_name)).all()


@router.get("/market/locations")
def market_locations(db: Session = Depends(get_db)):
    locs = db.scalars(select(MarketLocation).order_by(MarketLocation.id)).all()
    return [
        {
            "id": m.id,
            "market_name": m.market_name,
            "district": m.district,
            "state": m.state,
            "latitude": m.latitude,
            "longitude": m.longitude,
        }
        for m in locs
    ]


@router.get("/market/analyze")
def market_analyze(
    crop: str = "Tomato",
    lat: float = 13.9299,
    lng: float = 75.5681,
    horizon: int = 14,
    db: Session = Depends(get_db),
):
    return analyze_crop_market(db, crop_name=crop, farmer_lat=lat, farmer_lng=lng, horizon_days=horizon)


@router.post("/market/ingest-csv")
async def upload_market_csv(
    file: UploadFile = File(...),
    user: User = Depends(require_roles("admin", "company_partner")),
    db: Session = Depends(get_db),
):
    raw = await file.read()
    try:
        text = raw.decode("utf-8")
        return ingest_market_csv(db, text, default_source=f"CSV Upload ({file.filename})")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/agent/chat")
def agent_chat(body: AgentChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return run_multi_agent(db, user=user, message=body.message, language=body.language, confirmed=body.confirmed)


@router.get("/agent/history")
def agent_history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.id.desc()).limit(25)
    ).all()
    return [
        {
            "id": c.id,
            "language": c.language,
            "user_message": c.user_message,
            "routed_agent": c.routed_agent,
            "assistant_reply": c.assistant_reply,
            "requires_confirmation": c.requires_confirmation,
            "created_at": c.created_at.isoformat(),
        }
        for c in reversed(rows)
    ]


@router.get("/agent/logs")
def my_agent_logs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(AgentExecutionLog).where(AgentExecutionLog.user_id == user.id).order_by(AgentExecutionLog.id.desc()).limit(20)
    ).all()
    return [
        {
            "id": l.id,
            "intent": l.orchestrator_intent,
            "selected_agent": l.selected_agent,
            "tools_called": l.tools_called,
            "latency_ms": l.latency_ms,
            "status": l.status,
            "created_at": l.created_at.isoformat(),
        }
        for l in rows
    ]


@router.get("/voice/capabilities")
def get_voice_capabilities():
    return voice_capabilities()


@router.post("/voice/transcribe")
async def voice_transcribe(language: str = "kn", text_hint: str | None = None, user: User = Depends(current_user)):
    return await transcribe_audio_adapter(language=language, text_hint=text_hint)
