"""AI Video Studio: orchestration layer on top of the existing Khmer Studio.

The existing application is a local, single-user FastAPI app whose projects are
JSON folders under ``projects/`` and whose long-running work runs in the in-memory
``JOBS`` registry.  This package adds the multi-workflow studio (story -> video,
auto editor, translator/dubbing) without replacing any of that infrastructure.
"""

from .routes import init_context, router  # noqa: F401

__all__ = ["init_context", "router"]
