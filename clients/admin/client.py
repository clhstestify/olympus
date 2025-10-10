from __future__ import annotations

import asyncio
import json
from typing import Any, Dict

from clients.common.base import JSONStreamClient


HELP_TEXT = """Các lệnh khả dụng:
  help                                - Hiển thị trợ giúp
  load default                        - Nạp bộ câu hỏi mẫu
  add                                  - Thêm câu hỏi/cấu hình mới
  name <seat> <tên>                   - Đặt tên thí sinh
  score <seat> <delta> [lý do]        - Điều chỉnh điểm thủ công
  phase kd private                    - Bắt đầu phần Khởi động - lượt riêng
  phase kd shared                     - Bắt đầu phần Khởi động - lượt chung
  kd private <seat>                   - Hiển thị câu hỏi lượt riêng cho thí sinh <seat>
  kd shared                           - Hiển thị câu hỏi lượt chung tiếp theo
  finalize                            - Khóa câu hỏi đang mở
  obstacle start                      - Bắt đầu phần Vượt chướng ngại vật
  obstacle row <index> <seat>         - Mở hàng ngang <index> cho thí sinh <seat>
  obstacle keyword <seat> <đáp án>    - Ghi nhận đáp án chướng ngại vật
  obstacle central                    - Mở gợi ý trung tâm
  turbo start                         - Bắt đầu phần Tăng tốc
  turbo next                          - Câu hỏi Tăng tốc tiếp theo
  final start                         - Bắt đầu phần Về đích
  final next                          - Câu hỏi Về đích tiếp theo
  final finalize                      - Khóa câu hỏi Về đích hiện tại
  tiebreak start                      - Bắt đầu phần Câu hỏi phụ
  tiebreak next                       - Câu hỏi phụ tiếp theo
  state                               - Xem trạng thái chi tiết
  quit                                - Thoát
"""


class AdminClient(JSONStreamClient):
    def __init__(self, host: str, port: int):
        super().__init__(host, port)
        self.state: Dict[str, Any] = {}

    async def on_message(self, message: Dict[str, Any]):
        msg_type = message.get("type")
        if msg_type == "welcome":
            print("✅ Đã kết nối tới máy chủ với quyền Quản trị viên")
        elif msg_type == "state":
            self.state = message.get("state", {})
            self.render_state()
        elif msg_type == "event":
            self.state = message.get("state", self.state)
            self.render_event(message.get("event"))
        elif msg_type == "error":
            print(f"⚠️  Lỗi: {message.get('message')}")
        elif msg_type == "pong":
            pass
        else:
            print("📨", json.dumps(message, ensure_ascii=False))

    def render_state(self):
        contestants = self.state.get("contestants", [])
        print("\n📊 Điểm số hiện tại:")
        for c in contestants:
            print(
                f"  - Ghế {c['seat']}: {c['name']} — {c['score']} điểm"
                f"{' (đã dùng ngôi sao hy vọng)' if c.get('starUsed') else ''}"
            )
        print(
            f"  Pha: {self.state.get('phase')}"
            f" | Tiểu pha: {self.state.get('subphase')}"
        )

    def render_event(self, event: Dict[str, Any]):
        if not event:
            return
        etype = event.get("type")
        if etype == "score":
            print(
                f"Điểm ghế {event['seat']} {'tăng' if event['delta']>=0 else 'giảm'} {abs(event['delta'])} điểm"
                f" (lý do: {event.get('reason')})"
            )
        elif etype == "question:start":
            q = event.get("question", {})
            phase = event.get("phase")
            owner = event.get("seat") or event.get("owner")
            print(f"\n❓ [{phase}] Ghế {owner if owner else '-'}: {q.get('prompt')}")
        elif etype == "question:final":
            res = event.get("result", {})
            correctness = "đúng" if res.get("correct") else "sai"
            print(
                f"✅ Câu hỏi {res.get('questionId')} của ghế {res.get('owner')} {correctness}."
                f" Đáp án đúng: {event.get('correctAnswer')}"
            )
        elif etype == "obstacle:solved":
            print(
                f"🎉 Ghế {event['seat']} đã chinh phục chướng ngại vật với đáp án {event['answer']}"
                f" (+{event['points']} điểm)"
            )
        elif etype == "turbo:final":
            print("🚀 Kết quả câu hỏi Tăng tốc đã cập nhật.")
        else:
            print("ℹ️  Sự kiện:", json.dumps(event, ensure_ascii=False))

    async def command_loop(self):
        print(HELP_TEXT)
        while True:
            try:
                raw = await asyncio.to_thread(input, "admin> ")
            except (EOFError, KeyboardInterrupt):
                break
            if not raw:
                continue
            parts = raw.strip().split()
            if not parts:
                continue
            cmd = parts[0].lower()
            if cmd == "help":
                print(HELP_TEXT)
            elif cmd == "quit":
                break
            elif cmd == "load" and len(parts) >= 2 and parts[1] == "default":
                await self.send({"command": "load_default_questions"})
            elif cmd == "add":
                await self.handle_add_command()
            elif cmd == "name" and len(parts) >= 3:
                seat = int(parts[1])
                name = " ".join(parts[2:])
                await self.send({"command": "set_name", "payload": {"seat": seat, "name": name}})
            elif cmd == "score" and len(parts) >= 3:
                seat = int(parts[1])
                delta = int(parts[2])
                reason = " ".join(parts[3:]) if len(parts) > 3 else "manual"
                await self.send(
                    {"command": "adjust_score", "payload": {"seat": seat, "delta": delta, "reason": reason}}
                )
            elif cmd == "phase" and len(parts) >= 3:
                if parts[1] == "kd" and parts[2] == "private":
                    await self.send({"command": "khoi_dong_start_private"})
                elif parts[1] == "kd" and parts[2] == "shared":
                    await self.send({"command": "khoi_dong_start_shared"})
            elif cmd == "kd" and len(parts) >= 2:
                if parts[1] == "private" and len(parts) >= 3:
                    seat = int(parts[2])
                    await self.send({"command": "khoi_dong_next_private", "payload": {"seat": seat}})
                elif parts[1] == "shared":
                    await self.send({"command": "khoi_dong_next_shared"})
            elif cmd == "finalize":
                await self.send({"command": "finalize_question"})
            elif cmd == "obstacle" and len(parts) >= 2:
                sub = parts[1]
                if sub == "start":
                    await self.send({"command": "obstacle_start"})
                elif sub == "row" and len(parts) >= 4:
                    row = int(parts[2])
                    seat = int(parts[3])
                    await self.send({"command": "obstacle_open_row", "payload": {"row": row, "seat": seat}})
                elif sub == "keyword" and len(parts) >= 4:
                    seat = int(parts[2])
                    answer = " ".join(parts[3:])
                    await self.send(
                        {"command": "obstacle_keyword", "payload": {"seat": seat, "answer": answer}}
                    )
                elif sub == "central":
                    await self.send({"command": "obstacle_central"})
            elif cmd == "turbo":
                if len(parts) >= 2 and parts[1] == "start":
                    await self.send({"command": "tang_toc_start"})
                elif len(parts) >= 2 and parts[1] == "next":
                    await self.send({"command": "tang_toc_next"})
            elif cmd == "final":
                if len(parts) >= 2 and parts[1] == "start":
                    await self.send({"command": "ve_dich_start"})
                elif len(parts) >= 2 and parts[1] == "next":
                    await self.send({"command": "ve_dich_next"})
                elif len(parts) >= 2 and parts[1] == "finalize":
                    await self.send({"command": "ve_dich_finalize"})
            elif cmd == "tiebreak":
                if len(parts) >= 2 and parts[1] == "start":
                    await self.send({"command": "tiebreak_start"})
                elif len(parts) >= 2 and parts[1] == "next":
                    await self.send({"command": "tiebreak_next"})
            elif cmd == "state":
                await self.send({"command": "get_state"})
            else:
                print("⚠️  Lệnh không hợp lệ. Gõ 'help' để xem danh sách.")
        print("Đang thoát...")


    async def prompt(self, message: str) -> str:
        return await asyncio.to_thread(input, message)

    async def prompt_required(self, message: str) -> str:
        while True:
            value = (await self.prompt(message)).strip()
            if value:
                return value
            print("⚠️  Trường này không được để trống.")

    async def collect_question_payload(self) -> Dict[str, Any]:
        question_id = await self.prompt_required("ID câu hỏi: ")
        prompt = await self.prompt_required("Nội dung câu hỏi: ")
        answer = await self.prompt_required("Đáp án đúng: ")
        options_raw = (await self.prompt("Các lựa chọn (phân tách bằng |, bỏ trống nếu không): ")).strip()
        options = [opt.strip() for opt in options_raw.split("|") if opt.strip()]
        media = (await self.prompt("Đường dẫn media (bỏ trống nếu không): ")).strip()
        metadata_raw = (await self.prompt("Metadata JSON (bỏ trống nếu không): ")).strip()
        metadata: Dict[str, Any] = {}
        if metadata_raw:
            try:
                metadata = json.loads(metadata_raw)
            except json.JSONDecodeError:
                print("⚠️  Metadata không hợp lệ, bỏ qua.")
        payload: Dict[str, Any] = {"id": question_id, "prompt": prompt, "answer": answer}
        if options:
            payload["options"] = options
        if media:
            payload["media"] = media
        if metadata:
            payload["metadata"] = metadata
        return payload

    async def handle_add_command(self):
        print(
            "Chọn phần thi muốn thêm câu hỏi/thiết lập:\n"
            "  - kd-private / kd-shared\n"
            "  - obstacle-row / obstacle-central / obstacle-keyword\n"
            "  - turbo / final / tiebreak"
        )
        phase_choice = (await self.prompt("Nhập lựa chọn: ")).strip().lower()
        if not phase_choice:
            print("⚠️  Đã hủy thao tác.")
            return
        try:
            if phase_choice in {"kd-private", "khoi-dong-private"}:
                seat = int(await self.prompt_required("Ghế thí sinh (1-4): "))
                question = await self.collect_question_payload()
                payload = {"phase": "khoi_dong_private", "seat": seat, "question": question}
            elif phase_choice in {"kd-shared", "khoi-dong-shared"}:
                question = await self.collect_question_payload()
                payload = {"phase": "khoi_dong_shared", "question": question}
            elif phase_choice == "obstacle-row":
                question = await self.collect_question_payload()
                payload = {"phase": "obstacle_row", "question": question}
            elif phase_choice == "obstacle-central":
                question = await self.collect_question_payload()
                payload = {"phase": "obstacle_central", "question": question}
            elif phase_choice == "obstacle-keyword":
                keyword = await self.prompt_required("Từ khóa chướng ngại vật: ")
                payload = {"phase": "obstacle_keyword", "keyword": keyword}
            elif phase_choice == "turbo":
                question = await self.collect_question_payload()
                time_limit_raw = await self.prompt_required("Thời lượng (giây): ")
                payload = {
                    "phase": "tang_toc",
                    "question": question,
                    "timeLimit": float(time_limit_raw),
                }
            elif phase_choice == "final":
                question = await self.collect_question_payload()
                owner = int(await self.prompt_required("Ghế lựa chọn câu hỏi: "))
                value = int(await self.prompt_required("Điểm gốc: "))
                star_raw = (await self.prompt("Áp dụng ngôi sao hy vọng? (y/n, mặc định n): ")).strip().lower()
                star = star_raw.startswith("y")
                payload = {
                    "phase": "ve_dich",
                    "question": question,
                    "owner": owner,
                    "value": value,
                    "star": star,
                }
            elif phase_choice == "tiebreak":
                question = await self.collect_question_payload()
                payload = {"phase": "tiebreak", "question": question}
            else:
                print("⚠️  Lựa chọn không hợp lệ.")
                return
        except ValueError as exc:
            print(f"⚠️  Giá trị không hợp lệ: {exc}")
            return
        await self.send({"command": "add_question", "payload": payload})


async def main():
    client = AdminClient("127.0.0.1", 9100)
    await client.connect()
    await client.command_loop()
    await client.close()


if __name__ == "__main__":
    asyncio.run(main())
