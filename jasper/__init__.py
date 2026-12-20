"""JASPER: Just Another Smart Personal Errand Robot. An offline-first assistant engine."""
from .engine import COMMANDS, Engine, Result

__version__ = "0.15.0"
__all__ = ["Engine", "Result", "COMMANDS", "__version__"]
