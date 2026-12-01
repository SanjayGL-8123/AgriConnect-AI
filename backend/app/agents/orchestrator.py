"""7-Agent LangGraph Agricultural Assistant Orchestrator with grounded DB tools."""
import os
import time
from typing import TypedDict
from langgraph.graph import END, StateGraph
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..config import LANGUAGES_22, get_settings
from ..ml import analyze_crop_market
from ..models import (
    AgentExecutionLog, Bid, Conversation, CropListing, EquipmentProduct,
    FarmerProfile, User,
)
from ..rewards import points_balance

settings = get_settings()

# Verified general crop advisory facts (no unverified pesticide dosages)
CROP_ADVISORY_KB = {
    "tomato": "Harvest tomatoes at breaker-to-pink stage for distant mandis, grade by size/firmness, and pack in ventilated plastic crates to reduce transit bruising.",
    "rice": "Dry paddy to 12-14% moisture before storage or APMC sale to prevent fungal discoloration and qualify for Grade-A pricing.",
    "onion": "Cure harvested onions in shade for 7-10 days until necks tighten; remove split bulbs before grading to improve wholesale bids.",
    "wheat": "Ensure clean winnowing and moisture below 12% for Grade-A quality certification.",
    "cotton": "Pick dry open bolls separately from stained bolls and store away from moisture to preserve staple grade.",
    "maize": "Shell and sun-dry maize kernels to ~12% moisture and keep free of aflatoxin-prone damaged cobs.",
    "chilli": "Dry red chillies evenly on clean tarpaulins and sort by colour uniformity and stem integrity.",
}

KN_TEMPLATES = {
    "farmer_support": "ರೈತರ ನೋಂದಣಿ ಸಂಪೂರ್ಣ ಉಚಿತ. ನಿಮ್ಮ ಪ್ರೊಫೈಲ್ {pct}% ಪೂರ್ಣವಾಗಿದೆ. 'ಬೆಳೆ ಸೇರಿಸಿ' ಮೂಲಕ ಕನಿಷ್ಠ ಬೆಲೆ ಮತ್ತು ಪ್ರಮಾಣದೊಂದಿಗೆ ನಿಮ್ಮ ಬೆಳೆಯನ್ನು ಪಟ್ಟಿ ಮಾಡಿ.",
    "market_intel": "{crop}: ಇಂದಿನ ಉತ್ತಮ ಮಾರುಕಟ್ಟೆ {market} (₹{price}/ಕೆಜಿ). 14 ದಿನಗಳ ಅಂದಾಜು ಪ್ರವೃತ್ತಿ: {trend} ({pct}%). ಗಮನಿಸಿ: ಇದು ಮಾರುಕಟ್ಟೆ ದತ್ತಾಂಶ ಆಧಾರಿತ ಅಂದಾಜು ಮಾತ್ರ, ಖಚಿತ ಬೆಲೆ ಅಲ್ಲ.",
    "bidding": "ನಿಮ್ಮ ಸಕ್ರಿಯ ಪಟ್ಟಿಗಳು: {summary}. ಗಮನಿಸಿ: AI ನಿಮ್ಮ ಪರವಾಗಿ ಬಿಡ್ ಅನ್ನು ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಸ್ವೀಕರಿಸುವುದಿಲ್ಲ; ನೀವೇ ಪರಿಶೀಲಿಸಿ 'ಸ್ವೀಕರಿಸಿ' ಒತ್ತಿರಿ.",
    "rewards": "ನಿಮ್ಮ ಪ್ರಸ್ತುತ ಲಾಯಲ್ಟಿ ಪಾಯಿಂಟ್‌ಗಳು: {pts}. ಪಾಯಿಂಟ್‌ಗಳು ಕೃಷಿ ಉಪಕರಣ ರಿಯಾಯಿತಿಗಾಗಿ ಮಾತ್ರ (ನಗದು ಅಥವಾ ಸಾಲವಲ್ಲ). ರಿಯಾಯಿತಿ ಕೊಡುಗೆಗಳು: {deals}.",
    "equipment": "ಶಿಫಾರಸು ಮಾಡಲಾದ ಕೃಷಿ ಉಪಕರಣಗಳು: {items}.",
    "advisory": "ಬೆಳೆ ಸಲಹೆ ({crop}): {tip} (ರಾಸಾಯನಿಕ ಪ್ರಮಾಣಕ್ಕಾಗಿ ದಯವಿಟ್ಟು ಸ್ಥಳೀಯ ಕೃಷಿ ವಿಜ್ಞಾನ ಕೇಂದ್ರದ ತಜ್ಞರನ್ನು ಸಂಪರ್ಕಿಸಿ.)",
}


class AgentState(TypedDict, total=False):
    user_id: int
    language: str
    message: str
    confirmed: bool
    intent: str
    selected_agent: str
    tools_called: list[str]
    requires_confirmation: bool
    grounded_facts: str
    reply: str


def _detect_crop(msg: str) -> str:
    low = msg.lower()
    for c in ("tomato", "rice", "onion", "wheat", "cotton", "maize", "chilli"):
        if c in low:
            return c.title()
    if "ಟೊಮೆಟೊ" in msg or "टमाटर" in msg:
        return "Tomato"
    if "ಈರುಳ್ಳಿ" in msg or "प्याज" in msg:
        return "Onion"
    if "ಭತ್ತ" in msg or "ಅಕ್ಕಿ" in msg or "चावल" in msg:
        return "Rice"
    return "Tomato"


def run_multi_agent(db: Session, user: User, message: str, language: str = "kn", confirmed: bool = False) -> dict:
    start = time.monotonic()
    lang_code = language if language in LANGUAGES_22 else "kn"
    lang_name = LANGUAGES_22[lang_code]["name"]

    def orchestrator_node(state: AgentState) -> AgentState:
        m = state["message"].lower()
        requires_conf = any(w in m for w in ("accept bid", "auto accept", "buy now", "confirm order", "ಸ್ವೀಕರಿಸಿ"))
        if any(w in m for w in ("price", "mandi", "market", "forecast", "trend", "ಬೆಲೆ", "ಮಾರುಕಟ್ಟೆ", "भाव")):
            intent, agent = "market_intelligence", "Market Intelligence Agent"
        elif any(w in m for w in ("bid", "offer", "compare", "auction", "ಬಿಡ್", "बोली")):
            intent, agent = "bidding_assistant", "Bidding Assistant Agent"
        elif any(w in m for w in ("reward", "point", "loyalty", "discount", "redeem", "ಪಾಯಿಂಟ್")):
            intent, agent = "rewards_inquiry", "Rewards Agent"
        elif any(w in m for w in ("equipment", "sprayer", "drip", "seed", "tool", "machine", "ಉಪಕರಣ")):
            intent, agent = "equipment_recommendation", "Equipment Recommendation Agent"
        elif any(w in m for w in ("harvest", "moisture", "storage", "grow", "disease", "ಪೈರು", "ಬೆಳೆ ಸಲಹೆ", "advisory")):
            intent, agent = "crop_advisory", "Crop Advisory Agent"
        else:
            intent, agent = "farmer_support", "Farmer Support Agent"
        return {
            "intent": intent,
            "selected_agent": agent,
            "requires_confirmation": requires_conf,
            "tools_called": [],
        }

    def farmer_support_node(state: AgentState) -> AgentState:
        prof = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == user.id))
        pct = prof.profile_completion_pct if prof else 40
        facts = f"User role: {user.role}. Farmer registration is 100% free. Profile completion: {pct}%."
        if lang_code == "kn":
            reply = KN_TEMPLATES["farmer_support"].format(pct=pct)
        else:
            reply = (
                f"Farmer registration and marketplace access on AgriConnect are free. "
                f"Your profile is {pct}% complete. Use 'Add Crop Listing' to set quantity, quality grade, "
                f"minimum acceptable price, and receive live buyer bids."
            )
        return {"tools_called": ["profile_lookup"], "grounded_facts": facts, "reply": reply}

    def market_intel_node(state: AgentState) -> AgentState:
        crop = _detect_crop(state["message"])
        analysis = analyze_crop_market(db, crop)
        if not analysis.get("found"):
            reply = f"No historical market price records found for {crop} yet."
            return {"tools_called": ["analyze_crop_market"], "grounded_facts": reply, "reply": reply}
        bm = analysis["best_market"]
        facts = (
            f"Crop={analysis['crop']}, BestMarket={bm['market_name']} (₹{bm['price_per_kg']}/kg), "
            f"Trend={analysis['trend']} ({analysis['forecast_change_pct']}%), "
            f"Model={analysis['winning_model']}, Source={', '.join(analysis['dataset_sources'])}. "
            f"{analysis['confidence_note']}"
        )
        if lang_code == "kn":
            reply = KN_TEMPLATES["market_intel"].format(
                crop=analysis["crop"], market=bm["market_name"],
                price=bm["price_per_kg"], trend=analysis["trend"], pct=analysis["forecast_change_pct"],
            )
        else:
            reply = (
                f"{analysis['crop']}: Best recommended market is {bm['market_name']} at ₹{bm['price_per_kg']}/kg "
                f"(distance ~{bm['distance_km']} km). 14-day {analysis['winning_model']} forecast trend is "
                f"{analysis['trend']} ({analysis['forecast_change_pct']:+.1f}%). Note: prices are estimates from "
                f"{', '.join(analysis['dataset_sources'])}, not guaranteed future prices."
            )
        return {"tools_called": ["analyze_crop_market"], "grounded_facts": facts, "reply": reply}

    def bidding_assistant_node(state: AgentState) -> AgentState:
        listings = db.scalars(
            select(CropListing).where(CropListing.farmer_id == user.id).order_by(CropListing.id.desc()).limit(5)
        ).all()
        if not listings:
            listings = db.scalars(select(CropListing).where(CropListing.status == "open").limit(5)).all()
        parts: list[str] = []
        for l in listings:
            hi = db.scalar(select(func.max(Bid.bid_price)).where(Bid.listing_id == l.id, Bid.status == "active"))
            cnt = int(db.scalar(select(func.count(Bid.id)).where(Bid.listing_id == l.id)) or 0)
            parts.append(f"#{l.id} {l.crop_name} ({cnt} bids, highest ₹{hi or l.min_acceptable_price}/{l.unit})")
        summary = "; ".join(parts) if parts else "No active listings found"
        facts = f"Listings summary: {summary}. Human confirmation required; assistant never auto-accepts bids."
        if lang_code == "kn":
            reply = KN_TEMPLATES["bidding"].format(summary=summary)
        else:
            reply = (
                f"Active listing offers: {summary}. "
                "For your protection, AgriConnect AI never automatically accepts or rejects bids on your behalf—please review and confirm in your dashboard."
            )
        return {"tools_called": ["listings_and_bids_lookup"], "grounded_facts": facts, "reply": reply}

    def crop_advisory_node(state: AgentState) -> AgentState:
        crop = _detect_crop(state["message"]).lower()
        tip = CROP_ADVISORY_KB.get(
            crop,
            "Grade produce cleanly, dry grains to safe storage moisture, and verify APMC quality standards before dispatch.",
        )
        facts = f"Verified post-harvest advisory for {crop}: {tip}"
        if lang_code == "kn":
            reply = KN_TEMPLATES["advisory"].format(crop=crop.title(), tip=tip)
        else:
            reply = f"Advisory ({crop.title()}): {tip} Consult your local Krishi Vigyan Kendra (KVK) for any chemical or dosage guidance."
        return {"tools_called": ["verified_crop_kb"], "grounded_facts": facts, "reply": reply}

    def rewards_node(state: AgentState) -> AgentState:
        pts = points_balance(db, user.id)
        deals = db.scalars(
            select(EquipmentProduct).where(EquipmentProduct.is_active.is_(True), EquipmentProduct.points_required > 0).limit(3)
        ).all()
        deals_str = ", ".join(f"{d.name} ({d.sponsored_discount_pct}% off for {d.points_required} pts)" for d in deals) or "5% farmer discount on all equipment"
        facts = f"Reward points={pts}. Points are loyalty credits, not cash/loans. Deals: {deals_str}."
        if lang_code == "kn":
            reply = KN_TEMPLATES["rewards"].format(pts=pts, deals=deals_str)
        else:
            reply = (
                f"You currently have {pts} loyalty points. Points are platform loyalty credits for equipment "
                f"and input discounts (not cash or a loan). Eligible offers: {deals_str}."
            )
        return {"tools_called": ["reward_ledger_lookup"], "grounded_facts": facts, "reply": reply}

    def equipment_node(state: AgentState) -> AgentState:
        prods = db.scalars(select(EquipmentProduct).where(EquipmentProduct.is_active.is_(True)).limit(4)).all()
        items = "; ".join(f"{p.name} (₹{p.mrp:,.0f}, {p.farmer_discount_pct}% farmer off)" for p in prods)
        facts = f"Demo equipment catalog: {items}"
        if lang_code == "kn":
            reply = KN_TEMPLATES["equipment"].format(items=items)
        else:
            reply = f"Recommended equipment from the AgriConnect demo marketplace: {items}."
        return {"tools_called": ["equipment_catalog_lookup"], "grounded_facts": facts, "reply": reply}

    def route_intent(state: AgentState) -> str:
        return state["intent"]

    graph = StateGraph(AgentState)
    graph.add_node("orchestrator", orchestrator_node)
    graph.add_node("farmer_support", farmer_support_node)
    graph.add_node("market_intelligence", market_intel_node)
    graph.add_node("bidding_assistant", bidding_assistant_node)
    graph.add_node("crop_advisory", crop_advisory_node)
    graph.add_node("rewards_inquiry", rewards_node)
    graph.add_node("equipment_recommendation", equipment_node)

    graph.set_entry_point("orchestrator")
    graph.add_conditional_edges(
        "orchestrator",
        route_intent,
        {
            "farmer_support": "farmer_support",
            "market_intelligence": "market_intelligence",
            "bidding_assistant": "bidding_assistant",
            "crop_advisory": "crop_advisory",
            "rewards_inquiry": "rewards_inquiry",
            "equipment_recommendation": "equipment_recommendation",
        },
    )
    for node_name in (
        "farmer_support", "market_intelligence", "bidding_assistant",
        "crop_advisory", "rewards_inquiry", "equipment_recommendation",
    ):
        graph.add_edge(node_name, END)

    compiled = graph.compile()
    result = compiled.invoke({"user_id": user.id, "language": lang_code, "message": message, "confirmed": confirmed})
    reply = result["reply"]

    # Optional configured LLM rephrasing in target scheduled Indian language using ONLY grounded_facts
    llm_used = "grounded-langgraph-fallback"
    if settings.ANTHROPIC_API_KEY and lang_code != "en":
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
            resp = client.messages.create(
                model=settings.ANTHROPIC_MODEL,
                max_tokens=350,
                system=(
                    f"Translate and present the verified AgriConnect facts ONLY in {lang_name} using short, clear sentences. "
                    "Never change numbers, never invent prices or bids, and never confirm automatic bid acceptance."
                ),
                messages=[{"role": "user", "content": f"User asked: {message}\nVerified facts: {result['grounded_facts']}"}],
            )
            text_out = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
            if text_out.strip():
                reply = text_out.strip()
                llm_used = f"anthropic:{settings.ANTHROPIC_MODEL}"
        except Exception:
            pass

    latency_ms = int((time.monotonic() - start) * 1000)
    conv = Conversation(
        user_id=user.id,
        language=lang_code,
        user_message=message,
        routed_agent=result["selected_agent"],
        assistant_reply=reply,
        requires_confirmation=bool(result.get("requires_confirmation", False)),
    )
    db.add(conv)
    db.flush()

    db.add(AgentExecutionLog(
        conversation_id=conv.id,
        user_id=user.id,
        orchestrator_intent=result["intent"],
        selected_agent=result["selected_agent"],
        tools_called=",".join(result.get("tools_called", [])),
        latency_ms=latency_ms,
        status="success",
    ))
    db.commit()

    return {
        "conversation_id": conv.id,
        "language": lang_code,
        "language_name": lang_name,
        "intent": result["intent"],
        "routed_agent": result["selected_agent"],
        "tools_called": result.get("tools_called", []),
        "requires_confirmation": bool(result.get("requires_confirmation", False)),
        "provider": llm_used,
        "latency_ms": latency_ms,
        "reply": reply,
    }
