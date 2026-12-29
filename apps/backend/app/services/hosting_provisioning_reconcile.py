from sqlalchemy.orm import Session
from app import models
from app.services.hosting_edge_handoff import HostingOriginError, reconcile_project_edge
from app.services.hosting_product import ACTIVE_WORKFLOW_STATUSES, reconcile


def run_hosting_provisioning_reconcile(db: Session, limit: int = 100) -> dict:
    return reconcile(db, limit, models, reconcile_project_edge, HostingOriginError)
