from __future__ import annotations

import asyncio
import inspect
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Contestant:
    seat: int
    name: str = "Thí sinh"
    score: int = 0
    star_used: bool = False
    eliminated: bool = False
    last_answer: Optional[str] = None
    last_answer_time: Optional[float] = None
    buzz_disabled_until: float = 0.0

    def to_public(self) -> Dict[str, Any]:
        return {
            "seat": self.seat,
            "name": self.name,
            "score": self.score,
            "starUsed": self.star_used,
            "eliminated": self.eliminated,
        }

    def to_admin(self) -> Dict[str, Any]:
        data = self.to_public()
        data.update(
            {
                "lastAnswer": self.last_answer,
                "lastAnswerTime": self.last_answer_time,
                "buzzDisabledUntil": self.buzz_disabled_until,
            }
        )
        return data


@dataclass
class Question:
    id: str
    prompt: str
    answer: str
    options: Optional[List[str]] = None
    media: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Question":
        return cls(
            id=data["id"],
            prompt=data["prompt"],
            answer=data["answer"],
            options=data.get("options"),
            media=data.get("media"),
            metadata=data.get("metadata", {}),
        )

    def to_public(self) -> Dict[str, Any]:
        payload = {
            "id": self.id,
            "prompt": self.prompt,
            "options": self.options,
            "media": self.media,
            "metadata": self.metadata,
        }
        return payload


class TimerHandle:
    def __init__(self, loop: asyncio.AbstractEventLoop, delay: float, callback, *args):
        self._loop = loop
        self._callback = callback
        self._args = args
        self._completed = asyncio.Event()
        self._cancelled = False
        self._task = loop.create_task(self._job(delay))

    async def _job(self, delay: float):
        try:
            await asyncio.sleep(delay)
            if self._cancelled:
                return
            result = self._callback(*self._args)
            if inspect.isawaitable(result):
                await result
        finally:
            self._completed.set()

    def cancel(self):
        if not self._task.done():
            self._cancelled = True
            self._task.cancel()

    async def wait(self):
        await self._completed.wait()


def normalize_answer(value: str) -> str:
    return "".join(ch.lower() for ch in value.strip())


def timestamp() -> float:
    return time.time()
