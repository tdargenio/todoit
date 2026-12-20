"""Account seam for future sign-in / sync. No network code.

Signing in needs a hosted backend that does not exist yet. ``LocalAccount`` is
the only implementation: always local, always signed out.
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Account(Protocol):
    def signed_in(self) -> bool: ...
    def user(self) -> dict[str, Any] | None: ...
    def sign_in(self, **credentials: Any) -> bool: ...
    def sign_out(self) -> None: ...


class LocalAccount:
    provider = "local"

    def signed_in(self) -> bool:
        return False

    def user(self) -> dict[str, Any] | None:
        return None

    def sign_in(self, **credentials: Any) -> bool:
        return False  # nothing to sign in to yet

    def sign_out(self) -> None:
        return None

    def status(self) -> dict[str, Any]:
        u = self.user()
        return {"signed_in": self.signed_in(), "provider": self.provider,
                "email": (u or {}).get("email")}
