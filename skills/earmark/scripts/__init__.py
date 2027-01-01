"""earmark as a Python package: from earmark import review, report"""
from .earmark import VERSION as __version__, Stop, command, report, review

__all__ = ["Stop", "command", "report", "review", "__version__"]
