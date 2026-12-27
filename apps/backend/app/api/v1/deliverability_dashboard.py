import asyncio

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.deps import require_actual_platform_owner
from app.db.session import get_db
from app.services.deliverability_dashboard import dashboard, inventory

router = APIRouter(tags=["deliverability"])


@router.get("/imail/deliverability", dependencies=[Depends(require_actual_platform_owner)])
def hosted_deliverability(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    domains = inventory(db)
    # Return the connection to the pool before waiting for network responses.
    db.close()
    return asyncio.run(dashboard(domains))
