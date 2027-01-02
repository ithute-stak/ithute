"""Compatibility aliases for the Hardware package."""
from app.services.hardware_product import hardware_model_evaluation as _implementation

MIN_EVALUATION_SAMPLES = _implementation.MIN_EVALUATION_SAMPLES
MIN_PRECISION = _implementation.MIN_PRECISION
MIN_RECALL = _implementation.MIN_RECALL
MAX_FALSE_POSITIVE_RATE = _implementation.MAX_FALSE_POSITIVE_RATE
MAX_BRIER_SCORE = _implementation.MAX_BRIER_SCORE
MAX_F1_REGRESSION = _implementation.MAX_F1_REGRESSION
MAX_BRIER_REGRESSION = _implementation.MAX_BRIER_REGRESSION
DEFAULT_THRESHOLD = _implementation.DEFAULT_THRESHOLD
_probability = _implementation._probability
classification_metrics = _implementation.classification_metrics
error_metric = _implementation.error_metric
promotion_decision = _implementation.promotion_decision
evaluate_candidate = _implementation.evaluate_candidate
promotion_policy = _implementation.promotion_policy
