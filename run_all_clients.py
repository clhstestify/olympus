#!/usr/bin/env python3
"""Chạy đồng thời 6 client Olympia trong cùng một cửa sổ."""

from __future__ import annotations

import asyncio
import signal
import sys
from typing import List, Tuple

CLIENT_MODULES: List[Tuple[str, str]] = [
    ("Quản trị viên", "clients.admin.client"),
    ("Màn hình trình chiếu", "clients.display.client"),
    ("Thí sinh 1", "clients.contestant1.client"),
    ("Thí sinh 2", "clients.contestant2.client"),
    ("Thí sinh 3", "clients.contestant3.client"),
    ("Thí sinh 4", "clients.contestant4.client"),
]


async def launch_all():
    processes: List[Tuple[str, asyncio.subprocess.Process]] = []
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    def _request_stop(*_: object):
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_stop)
        except NotImplementedError:
            # add_signal_handler không khả dụng trên Windows khi dùng event loop mặc định
            pass

    try:
        for name, module in CLIENT_MODULES:
            cmd = [sys.executable, "-m", module]
            proc = await asyncio.create_subprocess_exec(*cmd)
            processes.append((name, proc))
            print(f"🚀 Đã khởi chạy {name} (PID {proc.pid})")

        waiters = [asyncio.create_task(proc.wait()) for _, proc in processes]
        done, pending = await asyncio.wait(
            waiters + [asyncio.create_task(stop_event.wait())],
            return_when=asyncio.FIRST_COMPLETED,
        )

        if stop_event.is_set():
            print("⛔ Nhận yêu cầu dừng, đang tắt toàn bộ client...")
        else:
            print("⚠️ Một client đã kết thúc, đang tắt các client còn lại...")
    finally:
        for name, proc in processes:
            if proc.returncode is None:
                proc.terminate()
                print(f"🛑 Đã gửi tín hiệu dừng tới {name}")
        await asyncio.gather(
            *(proc.wait() for _, proc in processes), return_exceptions=True
        )


async def main():
    await launch_all()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
