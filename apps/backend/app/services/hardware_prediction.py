"""Compatibility aliases for the Hardware package."""
from app.services.hardware_product import hardware_prediction as _implementation

ensemble_signals = _implementation.ensemble_signals
MIN_BASELINE_SAMPLES = _implementation.MIN_BASELINE_SAMPLES
TARGET_BASELINE_SAMPLES = _implementation.TARGET_BASELINE_SAMPLES
EPSILON = _implementation.EPSILON
MetricPoint = _implementation.MetricPoint
BaselineMetric = _implementation.BaselineMetric
_clean = _implementation._clean
_mad = _implementation._mad
_slope = _implementation._slope
_metric = _implementation._metric
_counter_delta = _implementation._counter_delta
_mapping_number = _implementation._mapping_number
_media_errors = _implementation._media_errors
LATENCY_BUCKET_UPPER_MS = _implementation.LATENCY_BUCKET_UPPER_MS
_histogram = _implementation._histogram
_histogram_percentile = _implementation._histogram_percentile
derive_rate_features = _implementation.derive_rate_features
predict_hardware_drift = _implementation.predict_hardware_drift
