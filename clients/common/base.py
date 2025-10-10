from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, Optional


class JSONStreamClient:
    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self.connected = asyncio.Event()

    async def connect(self):
        self.reader, self.writer = await asyncio.open_connection(self.host, self.port)
        self.connected.set()
        asyncio.create_task(self._read_loop())

    async def _read_loop(self):
        assert self.reader is not None
        while not self.reader.at_eof():
            raw = await self.reader.readline()
            if not raw:
                break
            try:
                message = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                continue
            await self.on_message(message)

    async def on_message(self, message: Dict[str, Any]):
        raise NotImplementedError

    async def send(self, payload: Dict[str, Any]):
        await self.connected.wait()
        assert self.writer is not None
        data = json.dumps(payload, ensure_ascii=False) + "\n"
        self.writer.write(data.encode("utf-8"))
        await self.writer.drain()

    async def close(self):
        if self.writer and not self.writer.is_closing():
            self.writer.close()
            await self.writer.wait_closed()
