from __future__ import annotations

import asyncio
import threading
from typing import Any, Awaitable, Callable, Dict

from clients.common.base import JSONStreamClient


class ContestantClient(JSONStreamClient):
    def __init__(self, host: str, port: int, seat: int):
        super().__init__(host, port)
        self.seat = seat
        self.state: Dict[str, Any] = {}
        self.role_name = f"Thí sinh {seat}"
        self._buzzer_window: _BuzzerWindow | None = None

    async def on_message(self, message: Dict[str, Any]):
        msg_type = message.get("type")
        if msg_type == "welcome":
            print(f"🙋 {self.role_name} đã kết nối tới máy chủ")
        elif msg_type in {"state", "event"}:
            self.state = message.get("state", self.state)
            self.render()
        elif msg_type == "buzz_ack":
            if message.get("accepted"):
                print("🔔 Bạn đã giành quyền trả lời!")
            else:
                print("⛔ Không thể bấm chuông lúc này")
        elif msg_type == "obstacle_ack":
            print("🎯" if message.get("success") else "❌", "Câu trả lời chướng ngại vật đã được ghi nhận")
        elif msg_type == "error":
            print("⚠️", message.get("message"))

    def render(self):
        contestant = next((c for c in self.state.get("contestants", []) if c.get("seat") == self.seat), None)
        if contestant:
            print(f"Điểm hiện tại: {contestant.get('score')} điểm")
        question = self.state.get("currentQuestion")
        owner = self.state.get("questionOwner")
        if question and (owner is None or owner == self.seat or self.state.get("phase") in {"tang_toc", "ve_dich"}):
            print(f"❓ Câu hỏi: {question.get('prompt')}")
            if question.get("options"):
                for idx, opt in enumerate(question.get("options"), start=1):
                    print(f"  {idx}. {opt}")
            if owner:
                print(f"👤 Người đang trả lời: Ghế {owner}")

    async def send_buzz(self, source: str = "command"):
        await self.send({"action": "buzz"})
        prefix = "\n" if source == "button" else ""
        print(f"{prefix}🔔 Đã bấm chuông")

    def start_buzzer_button(self, loop: asyncio.AbstractEventLoop):
        if self._buzzer_window is not None:
            return
        try:
            self._buzzer_window = _BuzzerWindow(
                seat=self.seat,
                loop=loop,
                buzz_coroutine=lambda: self.send_buzz(source="button"),
            )
            self._buzzer_window.start()
            print("🖱️ Đã mở cửa sổ bấm chuông. Có thể đóng nếu không cần.")
        except RuntimeError as exc:
            print(f"⚠️ Không thể tạo nút bấm chuông: {exc}")

    def stop_buzzer_button(self):
        if self._buzzer_window is not None:
            self._buzzer_window.close()
            self._buzzer_window = None

    async def interaction_loop(self):
        help_text = (
            "Các lệnh: answer <đáp án>, buzz (!), solve <đáp án chướng ngại vật>, state, help, quit"
            "\nCó thể gõ trực tiếp đáp án để gửi mà không cần tiền tố lệnh."
            "\nNgoài ra có cửa sổ riêng với nút 'Bấm chuông'."
        )
        print(help_text)
        while True:
            try:
                raw = await asyncio.to_thread(input, f"ts{self.seat}> ")
            except (EOFError, KeyboardInterrupt):
                break
            if not raw:
                continue
            raw = raw.strip()
            parts = raw.split()
            if not parts:
                continue
            cmd = parts[0].lower()
            if cmd == "help":
                print(help_text)
            elif cmd == "quit":
                break
            elif cmd == "answer" and len(parts) >= 2:
                answer = " ".join(parts[1:])
                await self.send({"action": "answer", "answer": answer})
                print("📨 Đã gửi đáp án.")
            elif cmd == "answer":
                print("⚠️  Vui lòng nhập đáp án sau lệnh answer")
            elif cmd == "buzz" or raw == "!":
                await self.send_buzz()
            elif cmd == "solve" and len(parts) >= 2:
                answer = " ".join(parts[1:])
                await self.send({"action": "solve_obstacle", "answer": answer})
                print("📨 Đã gửi đáp án chướng ngại vật.")
            elif cmd == "solve":
                print("⚠️  Vui lòng nhập đáp án chướng ngại vật sau lệnh solve")
            elif cmd == "state":
                self.render()
            else:
                await self.send({"action": "answer", "answer": raw})
                print("📨 Đã gửi đáp án.")
        print("Tạm biệt!")


async def run_client(host: str, port: int, seat: int):
    client = ContestantClient(host, port, seat)
    await client.connect()
    loop = asyncio.get_running_loop()
    client.start_buzzer_button(loop)
    try:
        await client.interaction_loop()
    finally:
        client.stop_buzzer_button()
        await client.close()


class _BuzzerWindow:
    def __init__(
        self,
        *,
        seat: int,
        loop: asyncio.AbstractEventLoop,
        buzz_coroutine: Callable[[], Awaitable[None]],
    ) -> None:
        try:
            import tkinter as tk
        except Exception as exc:  # pragma: no cover - platform dependent
            raise RuntimeError("Thiếu thư viện giao diện tkinter") from exc

        self._tk = tk
        self._seat = seat
        self._loop = loop
        self._buzz_coroutine = buzz_coroutine
        self._root: tk.Tk | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:  # pragma: no cover - UI thread
        tk = self._tk
        self._root = tk.Tk()
        self._root.title(f"Thí sinh {self._seat} - Bấm chuông")
        self._root.resizable(False, False)

        frame = tk.Frame(self._root, padx=24, pady=24)
        frame.pack(fill=tk.BOTH, expand=True)

        label = tk.Label(
            frame,
            text="Sẵn sàng bấm chuông khi được phép",
            font=("Helvetica", 12),
        )
        label.pack(pady=(0, 12))

        button = tk.Button(
            frame,
            text="🔔  Bấm chuông",
            font=("Helvetica", 18, "bold"),
            width=18,
            command=self._on_buzz,
        )
        button.pack()

        self._root.protocol("WM_DELETE_WINDOW", self.close)
        self._root.mainloop()

    def _on_buzz(self) -> None:
        def schedule() -> None:
            asyncio.create_task(self._buzz_coroutine())

        self._loop.call_soon_threadsafe(schedule)

    def close(self) -> None:
        root = self._root
        if root is not None:
            try:
                root.after(0, root.destroy)
            except Exception:  # pragma: no cover - defensive
                pass
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=1)
