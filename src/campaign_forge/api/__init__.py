"""The HTTP API (ADR-034). Requires the ``[api]`` extra."""

from __future__ import annotations

from .app import create_app
from .gate import API_KEY_HEADER

__all__ = ["API_KEY_HEADER", "create_app"]
