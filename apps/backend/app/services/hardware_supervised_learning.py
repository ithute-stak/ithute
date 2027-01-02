"""Compatibility aliases for the Hardware package."""
from app.services.hardware_product import hardware_supervised_learning as _implementation

MIN_LABEL_CONFIDENCE = _implementation.MIN_LABEL_CONFIDENCE
MIN_BINARY_LABELS = _implementation.MIN_BINARY_LABELS
MIN_PER_CLASS = _implementation.MIN_PER_CLASS
MIN_DISTINCT_SERVERS = _implementation.MIN_DISTINCT_SERVERS
MAX_CLASS_IMBALANCE_RATIO = _implementation.MAX_CLASS_IMBALANCE_RATIO
BINARY_POSITIVE = _implementation.BINARY_POSITIVE
BINARY_NEGATIVE = _implementation.BINARY_NEGATIVE
_value = _implementation._value
supervised_training_readiness = _implementation.supervised_training_readiness
