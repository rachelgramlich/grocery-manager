"""``python -m grocery_manager`` delegates to the CLI."""

from __future__ import annotations

from src.grocery_manager.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main())
