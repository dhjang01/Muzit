from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text

from database import engine, get_db, SessionLocal
from storage_upgrade import upgrade_tokens
import models
from services.playlist_labels import warm_labels, warming_up
from routers import recommendations, exports, preferences, report

models.Base.metadata.create_all(bind=engine)
upgrade_tokens(SessionLocal)


@asynccontextmanager
async def lifespan(app):
    warm_labels()
    yield


app = FastAPI(lifespan=lifespan, title="Team 5 통합 백엔드 서버")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(recommendations.router)
app.include_router(exports.router)
app.include_router(preferences.router)
app.include_router(report.router)

@app.get("/ready", include_in_schema=False)
def deployment_ready(db: Session = Depends(get_db)):
    if warming_up():
        raise HTTPException(503, "Preparing the label model")
    return health_check(db)


@app.get("/health")
@app.get("/")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "message": "Team 5 통합 백엔드 및 MySQL DB 정상 작동 중!"}
