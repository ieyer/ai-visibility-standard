"""Negency v1 体检引擎（独立版）。"""

from .audit import run_audit
from .export import render_audit

# Single source of truth for the package version; pyproject.toml reads this
# via [tool.setuptools.dynamic]. Bump here only.
__version__ = "0.1.0"  # PLACEHOLDER: confirm before first release

__all__ = ["render_audit", "run_audit", "__version__"]
