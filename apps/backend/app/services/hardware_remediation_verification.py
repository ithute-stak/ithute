"""Compatibility aliases for the Hardware package."""
from app.services.hardware_product import hardware_remediation_verification as _implementation

MIN_VERIFICATION_SAMPLES = _implementation.MIN_VERIFICATION_SAMPLES
TARGET_VERIFICATION_SAMPLES = _implementation.TARGET_VERIFICATION_SAMPLES
METRICS = _implementation.METRICS
_number = _implementation._number
_relevant_metrics = _implementation._relevant_metrics
verify_remediation = _implementation.verify_remediation
