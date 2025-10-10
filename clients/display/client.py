from __future__ import annotations

import asyncio
import json
from typing import Any, Dict

from clients.common.base import JSONStreamClient


class DisplayClient(JSONStreamClient):
    def __init__(self, host: str, port: int):
        super().__init__(host, port)
        self.state: Dict[str, Any] = {}

    async def on_message(self, message: Dict[str, Any]):
        msg_type = message.get("type")
        if msg_type == "welcome":
            print("📺 Kết nối thành công tới kênh trình chiếu")
        elif msg_type in {"state", "event"}:
            self.state = message.get("state", self.state)
            self.render()
        elif msg_type == "error":
            print(f"⚠️  Lỗi: {message.get('message')}")
        else:
            print("ℹ️", json.dumps(message, ensure_ascii=False))

    def render(self):
        contestants = self.state.get("contestants", [])
        phase = self.state.get("phase")
        sub = self.state.get("subphase")
        print("\033c", end="")  # clear screen
        print("================ ĐƯỜNG LÊN ĐỈNH OLYMPIA ================")
        print(f"Pha hiện tại: {phase} | Tiểu pha: {sub}")
        print("--------------------------------------------------------")
        for c in contestants:
            status = " (bị loại)" if c.get("eliminated") else ""
            print(f"Ghế {c['seat']}: {c['name']:<20} {c['score']:>4} điểm{status}")
        print("--------------------------------------------------------")
        question = self.state.get("currentQuestion")
        if question:
            print(f"Câu hỏi: {question.get('prompt')}")
            if question.get("options"):
                print("Các lựa chọn:")
                for idx, opt in enumerate(question.get("options"), start=1):
                    print(f"  {idx}. {opt}")
        media = self.state.get("media") or {}
        background = media.get("background")
        ost = media.get("ost")
        if background:
            print(f"🎨 Phông nền trình bày: {background}")
        if ost:
            print(f"🎵 OST hiện tại: {ost}")
        deadline = self.state.get("questionDeadline")
        if deadline:
            print(f"⏳ Thời hạn trả lời: {deadline:.2f}")
        owner = self.state.get("questionOwner")
        if owner:
            print(f"👤 Người trả lời: Ghế {owner}")


async def main():
    client = DisplayClient("127.0.0.1", 9101)
    await client.connect()
    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
