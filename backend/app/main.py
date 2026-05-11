"""
Hali FastAPI Application

Registers all routers, configures CORS, mounts WebSocket endpoint,
and runs startup checks.
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.logging import configure_logging, logger
from app.api.v1.endpoints import risk, flood, crossings, blockages, alerts, planning, decisions, ws

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    logger.info("Hali API starting", env=settings.APP_ENV)
    yield
    logger.info("Hali API shutting down")


app = FastAPI(
    title="Hali — Flood Intelligence Platform",
    description="AI-driven flood intelligence for Nairobi's informal settlements.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "https://hali.go.ke"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── REST routers ──────────────────────────────────────────────────────────────
app.include_router(risk.router,      prefix="/api/v1/risk",          tags=["Engine 1 — Risk"])
app.include_router(flood.router,     prefix="/api/v1/flood",         tags=["Engine 2 — Flood"])
app.include_router(blockages.router, prefix="/api/v1/blockages",     tags=["Engine 2 — Blockages"])
app.include_router(crossings.router, prefix="/api/v1/crossings",     tags=["Engine 3 — Crossings"])
app.include_router(alerts.router,    prefix="/api/v1/alerts",        tags=["Alerts"])
app.include_router(planning.router,  prefix="/api/v1/infrastructure", tags=["Planning"])
app.include_router(decisions.router, prefix="/api/v1/decisions",     tags=["Decision Log"])

# ── WebSocket ─────────────────────────────────────────────────────────────────
app.include_router(ws.router, tags=["WebSocket"])


@app.get("/health")
def health():
    return {"status": "ok", "platform": "Hali Flood Intelligence"}
