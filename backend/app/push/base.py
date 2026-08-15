from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..config import PushSettings


@dataclass
class PushMessage:
    title: str
    body: str
    link: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class PushChannel(ABC):
    name = "base"

    @abstractmethod
    def send(self, settings: PushSettings, message: PushMessage) -> dict[str, Any]:
        raise NotImplementedError


REGISTRY: dict[str, PushChannel] = {}


def register(channel: type[PushChannel] | PushChannel) -> PushChannel:
    instance = channel() if isinstance(channel, type) else channel
    REGISTRY[instance.name] = instance
    return instance


def get_channel(name: str) -> PushChannel | None:
    return REGISTRY.get(name)
