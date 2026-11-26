"""Base enricher class and registry (Flowsint-style)."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import Any, Callable, Optional

from hci_osint.store import Store
from hci_osint.types import Finding, Node

ENRICHERS: dict[str, type["Enricher"]] = {}


def register(cls: type["Enricher"]) -> type["Enricher"]:
    ENRICHERS[cls.name] = cls
    return cls


def get_enricher(name: str) -> type["Enricher"]:
    if name not in ENRICHERS:
        raise KeyError(f"Unknown enricher: {name}. Available: {list(ENRICHERS)}")
    return ENRICHERS[name]


def list_enrichers() -> list[str]:
    return sorted(ENRICHERS.keys())


class Enricher(ABC):
    name: str = "base"
    description: str = ""
    # Which node types this enricher accepts
    input_types: list[str] = []

    def __init__(self, store: Store, **kwargs: Any):
        self.store = store
        self.kwargs = kwargs
        self._progress: Optional[Callable[[str, int, int], None]] = kwargs.get("progress")

    def report(self, message: str, done: int = 0, total: int = 0) -> None:
        if self._progress:
            self._progress(message, done, total)

    @abstractmethod
    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        """Run enricher on given nodes (or all matching nodes if None)."""

    def run_sync(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        return asyncio.run(self.run(nodes))

    def select_nodes(self, nodes: Optional[list[Node]], type_name: str) -> list[Node]:
        if nodes is not None:
            return [n for n in nodes if n.type.value == type_name]
        from hci_osint.types import NodeType

        return self.store.get_nodes(type=NodeType(type_name), limit=100_000)
