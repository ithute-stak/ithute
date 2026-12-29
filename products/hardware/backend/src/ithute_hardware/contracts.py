"""Compatibility API for the application composition root."""

from . import (
    diagnostics,
    hardware_ai,
    hardware_model_evaluation,
    hardware_model_registry,
    hardware_prediction,
    hardware_remediation_verification,
    hardware_shadow_validation,
    hardware_supervised_learning,
    hardware_training_dataset,
)

__all__ = [
    "diagnostics",
    "hardware_ai",
    "hardware_model_evaluation",
    "hardware_model_registry",
    "hardware_prediction",
    "hardware_remediation_verification",
    "hardware_shadow_validation",
    "hardware_supervised_learning",
    "hardware_training_dataset",
]
