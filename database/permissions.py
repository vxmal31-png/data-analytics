"""Presentation-layer role checks; API permissions remain authoritative."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def has_admin_role(profile: Mapping[str, Any] | None) -> bool:
    """Return whether an active profile has the administrator role."""
    return bool(
        profile
        and profile.get("role") == "admin"
        and profile.get("is_active") is True
    )


def require_admin(
    profile: Mapping[str, Any] | None, action: str
) -> None:
    """Guard admin-only UI actions without replacing API permissions."""
    if not has_admin_role(profile):
        raise PermissionError(f"Administrator role is required to {action}.")
