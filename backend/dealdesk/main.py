"""FastAPI application: the entry point uvicorn runs."""

from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from dealdesk.api import (
    brokers,
    buyers,
    clock,
    deals,
    digests,
    imports,
    log,
    quicklog,
    review,
    seller,
    steps,
    tracker,
)
from dealdesk.db import SessionDep

app = FastAPI(title="Dealdesk API", version="0.1.0")
app.include_router(clock.router, prefix="/api")
app.include_router(brokers.router, prefix="/api")
app.include_router(buyers.router, prefix="/api")
app.include_router(deals.router, prefix="/api")
app.include_router(digests.router, prefix="/api")
app.include_router(imports.router, prefix="/api")
app.include_router(log.router, prefix="/api")
app.include_router(quicklog.router, prefix="/api")
app.include_router(review.router, prefix="/api")
app.include_router(seller.router, prefix="/api")
app.include_router(steps.router, prefix="/api")
app.include_router(tracker.router, prefix="/api")


@app.get("/health")
def health(session: SessionDep) -> dict[str, str]:
    """Report whether the API is running and can reach the database."""
    try:
        session.execute(text("SELECT 1"))
    except OperationalError as exc:
        raise HTTPException(status_code=503, detail="database unreachable") from exc
    return {"status": "ok", "database": "ok"}
