"""Compatibility shim — use ``integrations.notion.list_logs``."""

from __future__ import annotations

from src.grocery_manager.integrations import _reexport_shim
from src.grocery_manager.integrations.notion import list_logs as _target

_reexport_shim.reexport_module(_target, globals())
