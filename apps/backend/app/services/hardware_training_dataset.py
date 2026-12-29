"""Compatibility aliases for the Hardware package."""
from app.services.hardware_product import hardware_training_dataset as _implementation

TRAINING_FEATURES = _implementation.TRAINING_FEATURES
BINARY_TARGETS = _implementation.BINARY_TARGETS
_number = _implementation._number
build_training_example = _implementation.build_training_example
dataset_summary = _implementation.dataset_summary
