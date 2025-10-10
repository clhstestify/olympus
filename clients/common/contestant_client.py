from __future__ import annotations

import asyncio
from typing import Any, Dict

from clients.common.base import JSONStreamClient


class ContestantClient(JSONStreamClient):
    def __init__(self, host: str, port: int, seat: int):
        super().__init__(host, port)
        self.seat = seat
        self.state: Dict[str, Any] = {}
        self.role_name = f"Thí sinh {seat}"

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

    async def interaction_loop(self):
        help_text = (
            "Các lệnh: answer <đáp án>, buzz, solve <đáp án chướng ngại vật>, state, help, quit"
        )
        print(help_text)
        while True:
            try:
                raw = await asyncio.to_thread(input, f"ts{self.seat}> ")
            except (EOFError, KeyboardInterrupt):
                break
            if not raw:
                continue
            parts = raw.strip().split()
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
            elif cmd == "buzz":
                await self.send({"action": "buzz"})
            elif cmd == "solve" and len(parts) >= 2:
                answer = " ".join(parts[1:])
                await self.send({"action": "solve_obstacle", "answer": answer})
            elif cmd == "state":
                self.render()
            else:
                print("⚠️  Lệnh không hợp lệ")
        print("Tạm biệt!")


async def run_client(host: str, port: int, seat: int):
    client = ContestantClient(host, port, seat)
    await client.connect()
    await client.interaction_loop()
    await client.close()
