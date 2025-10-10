from __future__ import annotations

import asyncio

from clients.common.contestant_client import run_client
from server.config import CONTESTANT_PORTS


async def main():
    seat = 2
    await run_client("127.0.0.1", CONTESTANT_PORTS[seat], seat)


if __name__ == "__main__":
    asyncio.run(main())
