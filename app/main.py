"""
app/main.py
-----------
FastAPI application entry point.

Registers:
  - All routers
  - Startup / shutdown lifecycle (pre-loads ML models)
  - Global exception handlers
  - CORS middleware
  - Request logging middleware
"""

import time, logging, traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.exceptions import RequestValidationError

from app.core.config import get_settings
from app.core.engine import get_engine
from app.models.schemas import HealthResponse, ErrorResponse
from app.routers import profile, chat, meal_plan, nutrition

settings = get_settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("dietary_api")


# ── Lifespan (startup / shutdown) ────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Pre-load all ML models and ChromaDB collections at startup."""
    log.info("🚀 Starting AI Dietary Assistant API...")
    engine = get_engine()
    # Trigger lazy loaders to warm up models now
    log.info(f"  📥 Loading embedding model: {settings.EMBED_MODEL_NAME}")
    _ = engine.embed_model
    log.info(f"  📥 Loading LLM: {settings.LLM_MODEL_NAME}")
    _ = engine.tokenizer
    _ = engine.llm
    log.info(f"  🗄️  Connecting to ChromaDB at: {settings.CHROMA_DB_PATH}")
    _ = engine.nutrition_col
    _ = engine.medical_col
    mc = engine.mc_col
    log.info(f"  {'✅' if mc else '⚠️ '} multicountry_foods: {'loaded' if mc else 'not found (run Day 15-21 notebook first)'}")
    log.info("✅ All components ready. Accepting requests.")
    yield
    log.info("👋 Shutting down AI Dietary Assistant API.")


# ── App factory ──────────────────────────────────────────────────

app = FastAPI(
    title        = settings.APP_NAME,
    version      = settings.APP_VERSION,
    description  = settings.APP_DESCRIPTION,
    lifespan     = lifespan,
    docs_url     = "/docs",
    redoc_url    = "/redoc",
    openapi_url  = "/openapi.json",
    openapi_tags = [
        {"name": "Health",        "description": "API status and model info"},
        {"name": "Profile",       "description": "User profile CRUD + food ratings + CF recommendations"},
        {"name": "Chat",          "description": "Main personalized dietary conversation endpoint"},
        {"name": "Meal Plan",     "description": "Generate personalized 1–7 day meal plans"},
        {"name": "Nutrition Info","description": "Search and look up food nutrition data"},
    ],
)


# ── Middleware ────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins  = ["*"],   # tighten in production
    allow_methods  = ["*"],
    allow_headers  = ["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)

@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    duration = round((time.time() - start) * 1000, 1)
    log.info(f"{request.method} {request.url.path} → {response.status_code} ({duration}ms)")
    response.headers["X-Response-Time-Ms"] = str(duration)
    return response


# ── Exception handlers ───────────────────────────────────────────

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Return clear, structured validation errors."""
    errors = []
    for e in exc.errors():
        loc = " → ".join(str(l) for l in e["loc"] if l != "body")
        errors.append({"field": loc, "message": e["msg"], "type": e["type"]})
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"error": "Validation failed", "detail": errors, "code": 422},
    )

@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return JSONResponse(
        status_code=404,
        content=ErrorResponse(
            error="Not found",
            detail=str(exc.detail) if hasattr(exc, "detail") else None,
            code=404).model_dump())

@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    log.error(f"Unhandled exception: {traceback.format_exc()}")
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(
            error="Internal server error",
            detail="An unexpected error occurred. Please try again.",
            code=500).model_dump())


# ── Routers ──────────────────────────────────────────────────────

app.include_router(profile.router)
app.include_router(chat.router)
app.include_router(meal_plan.router)
app.include_router(nutrition.router)


# ── Health / root endpoints ──────────────────────────────────────

@app.get(
    "/",
    response_model=HealthResponse,
    tags=["Health"],
    summary="API health check",
)
async def root(engine=None):
    """Returns API status and loaded model info."""
    eng = get_engine()
    return HealthResponse(
        status  = "healthy",
        version = settings.APP_VERSION,
        models  = {
            "embedding": settings.EMBED_MODEL_NAME,
            "llm":       settings.LLM_MODEL_NAME,
            "nutrition_db":    f"{eng.nutrition_col.count()} foods",
            "medical_db":      f"{eng.medical_col.count()} guidelines",
            "multicountry_db": f"{eng.mc_col.count()} foods" if eng.mc_col else "not loaded",
        },
    )

@app.get("/health", tags=["Health"], summary="Liveness probe")
async def health():
    return {"status": "ok"}
