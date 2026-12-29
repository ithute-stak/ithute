"""Compatibility aliases for the Hardware package."""
from app.services.hardware_product import hardware_ai as _implementation

FEATURES = _implementation.FEATURES
MIN_MODEL_SAMPLES = _implementation.MIN_MODEL_SAMPLES
ISOLATION_TREES = _implementation.ISOLATION_TREES
ISOLATION_SAMPLE_SIZE = _implementation.ISOLATION_SAMPLE_SIZE
SEED = _implementation.SEED
_finite = _implementation._finite
_mad = _implementation._mad
_feature_columns = _implementation._feature_columns
_c_factor = _implementation._c_factor
_build_tree = _implementation._build_tree
_path_length = _implementation._path_length
isolation_forest_signal = _implementation.isolation_forest_signal
change_point_signal = _implementation.change_point_signal
weibull_survival_projection = _implementation.weibull_survival_projection
ensemble_signals = _implementation.ensemble_signals
