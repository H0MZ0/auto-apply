from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.ai.chatgpt import router as chatgpt_router
from app.applications.forms import router as forms_router
from app.auth import owner_middleware
from app.auth import router as auth_router
from app.db import get_engine
from app.discovery.leads import router as leads_router
from app.discovery.matching import router as matching_router
from app.discovery.router import router as discovery_router
from app.documents import router as documents_router
from app.followups import router as followups_router
from app.gmail import router as gmail_router
from app.inbox import router as inbox_router
from app.notifications import router as operations_router
from app.overview import router as overview_router
from app.profile import router as profile_router

app = FastAPI(title="Internship Hunter AI", docs_url=None, redoc_url=None, openapi_url=None)
app.middleware("http")(owner_middleware)
app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(discovery_router)
app.include_router(leads_router)
app.include_router(matching_router)
app.include_router(documents_router)
app.include_router(forms_router)
app.include_router(gmail_router)
app.include_router(chatgpt_router)
app.include_router(inbox_router)
app.include_router(followups_router)
app.include_router(operations_router)
app.include_router(overview_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/ready")
def readiness() -> dict[str, str]:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("select 1"))
    except (SQLAlchemyError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ready"}
