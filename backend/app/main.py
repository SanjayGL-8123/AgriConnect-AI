"""AgriConnect AI FastAPI entrypoint: API routers, WebSockets, static frontend & uploads."""
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from .api import admin, auth, commerce, intelligence, marketplace
from .config import get_settings
from .models import SessionLocal, cache
from .models.seed import init_and_seed
from .notifications import hub

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    db = SessionLocal()
    try:
        init_and_seed(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="2.0.0",
    description="Intelligent Farmer-to-Market Direct Trading and Live Bidding Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (auth.router, marketplace.router, commerce.router, intelligence.router, admin.router):
    app.include_router(router)


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "app": settings.APP_NAME,
        "database_dialect": "sqlite" if settings.DATABASE_URL.startswith("sqlite") else "postgresql",
        "cache_backend": cache.backend_name,
        "demo_mode": settings.DEMO_MODE,
    }


@app.websocket("/ws/live")
async def websocket_live(ws: WebSocket):
    await ws.accept()
    hub.clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(ws)


# Serve uploaded crop/equipment images
uploads_path = Path(settings.UPLOAD_DIR)
uploads_path.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_path)), name="uploads")

# Serve modular HTML5/CSS3/JS frontend without requiring React
frontend_dir = settings.BASE_DIR / "frontend"
if frontend_dir.exists():
    for sub in ("css", "js", "assets", "farmer", "buyer", "admin", "marketplace", "bidding", "assistant", "rewards", "equipment"):
        sub_path = frontend_dir / sub
        if sub_path.exists():
            app.mount(f"/{sub}", StaticFiles(directory=str(sub_path), html=True), name=f"fe-{sub}")

    @app.get("/", include_in_schema=False)
    def serve_index():
        return FileResponse(str(frontend_dir / "index.html"))

    @app.get("/favicon.ico", include_in_schema=False)
    def serve_favicon():
        return FileResponse(str(frontend_dir / "assets" / "favicon.svg"), media_type="image/svg+xml")
