from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from app.api import router
from app.config import ROOT
from app.db import Base, SessionLocal, engine
from app.mcp_server import mcp, mcp_app
from app.models import Dish, Restaurant
from app.seed import seed, seed_demo_users
from app.shop import ShopError

STATIC = ROOT / "app" / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        seed(session)
        seed_demo_users(session)
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy", lifespan=lifespan)
app.include_router(router)


@app.exception_handler(ShopError)
def shop_error(request: Request, error: ShopError):
    return JSONResponse({"detail": str(error)}, status_code=400)


@app.get("/health")
def health():
    with SessionLocal() as session:
        return {
            "status": "ok",
            "restaurants": session.scalar(select(func.count(Restaurant.id))),
            "dishes": session.scalar(select(func.count(Dish.id))),
        }


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/", mcp_app)  # serves /mcp, and must stay last because it catches everything
