"""AI hook interface. Disabled: nothing is wired to it yet."""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Provider(Protocol):
    def suggest(self, text: str, context: dict[str, Any]) -> str | None:
        """Return a suggestion for ``text`` or None."""
        ...


class NullProvider:
    """The default: never suggests anything and never touches the network."""

    def suggest(self, text: str, context: dict[str, Any]) -> str | None:
        return None
