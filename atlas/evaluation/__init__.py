"""Self-evaluation and continuous optimisation subsystem.

Measures real agent/task performance from persisted execution history,
compares planning strategies and configurations in isolated environments,
and applies optimisations only when measured metrics pass an explicit
acceptance criterion — otherwise it automatically reverts. Security
parameters are on a protected list the optimiser can never touch.
"""
from .engine import (PROTECTED_PARAMETERS, TUNABLE_PARAMETERS, EvaluationEngine,
                     ProtectedParameterError)

__all__ = ["EvaluationEngine", "ProtectedParameterError",
           "PROTECTED_PARAMETERS", "TUNABLE_PARAMETERS"]
