"""Leading-token strips shared by storage parsing and grocery junk checks."""

from __future__ import annotations

import re

# ``Optional: salt`` and ``(Optional) 1/2 bag hash browns`` both name a real ingredient.
_OPTIONAL_PREFIX_RE = re.compile(r"^(?:optional:|\(\s*optional\s*\)\s*[:,]?)\s*", re.IGNORECASE)


def optional_prefix(text: str) -> str:
    """The leading ``(Optional)`` / ``Optional:`` as written, or ``""``."""
    match = _OPTIONAL_PREFIX_RE.match(text.strip())
    return match.group(0).strip() if match else ""


def _strip_optional_prefix(text: str) -> str:
    return _OPTIONAL_PREFIX_RE.sub("", text).strip()


def _strip_or_prefix(text: str) -> str:
    if text.lower().startswith("or "):
        return text[3:].strip()
    return text


def _strip_leading_to_prefix(text: str) -> str:
    return re.sub(r"^to\s+(?=\d)", "", text, flags=re.IGNORECASE).strip()
