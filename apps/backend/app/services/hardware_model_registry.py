"""Compatibility aliases for the Hardware package."""
from app.services.hardware_product import hardware_model_registry as _implementation

error_metric = _implementation.error_metric
LIFECYCLE_ORDER = _implementation.LIFECYCLE_ORDER
ALLOWED_TRANSITIONS = _implementation.ALLOWED_TRANSITIONS
validate_transition = _implementation.validate_transition
model_quality_score = _implementation.model_quality_score
registry_summary = _implementation.registry_summary
