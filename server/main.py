from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Set

from .config import ADMIN_PORT, CONTESTANT_PORTS, DISPLAY_PORT, TICK_INTERVAL
from .game_engine import FinalQuestion, GameEngine
from .models import Question

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "questions.json"
MEDIA_FILE = Path(__file__).resolve().parent.parent / "data" / "media.json"


@dataclass(eq=False)
class ClientSession:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    role: str
    seat: Optional[int] = None

    async def send(self, payload: Dict[str, Any]):
        message = json.dumps(payload, ensure_ascii=False) + "\n"
        self.writer.write(message.encode("utf-8"))
        await self.writer.drain()

    def close(self):
        if not self.writer.is_closing():
            self.writer.close()


class OlympusServer:
    def __init__(self):
        self.loop = asyncio.get_event_loop()
        self.engine = GameEngine(self.loop)
        self.admin_clients: Set[ClientSession] = set()
        self.display_clients: Set[ClientSession] = set()
        self.contestant_clients: Dict[int, Set[ClientSession]] = {seat: set() for seat in CONTESTANT_PORTS}
        self.engine.set_listener(self.on_engine_event)
        self.tick_task: Optional[asyncio.Task] = None

    # ------------------------------------------------------------------

    def on_engine_event(self, payload: Dict[str, Any]):
        self.loop.create_task(self.broadcast_event(payload))

    async def broadcast_event(self, payload: Dict[str, Any]):
        message = {"type": "event", "event": payload, "state": self.engine.get_public_state()}
        targets = set(self.display_clients)
        for group in self.contestant_clients.values():
            targets.update(group)
        if targets:
            await asyncio.gather(*(client.send(message) for client in targets), return_exceptions=True)
        if self.admin_clients:
            admin_message = {
                "type": "event",
                "event": payload,
                "state": self.engine.get_admin_state(),
            }
            await asyncio.gather(*(client.send(admin_message) for client in self.admin_clients), return_exceptions=True)

    async def broadcast_state(self):
        public_state = {"type": "state", "state": self.engine.get_public_state()}
        admin_state = {"type": "state", "state": self.engine.get_admin_state()}
        targets = set(self.display_clients)
        for group in self.contestant_clients.values():
            targets.update(group)
        if targets:
            await asyncio.gather(*(client.send(public_state) for client in targets), return_exceptions=True)
        if self.admin_clients:
            await asyncio.gather(*(client.send(admin_state) for client in self.admin_clients), return_exceptions=True)

    # ------------------------------------------------------------------

    async def handle_admin(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        client = ClientSession(reader=reader, writer=writer, role="admin")
        self.admin_clients.add(client)
        await client.send({"type": "welcome", "role": "admin"})
        await client.send({"type": "state", "state": self.engine.get_admin_state()})
        try:
            while not reader.at_eof():
                raw = await reader.readline()
                if not raw:
                    break
                try:
                    data = json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError:
                    await client.send(
                        {
                            "type": "error",
                            "message": "Invalid admin message received. Closing connection.",
                        }
                    )
                    break
                await self.process_admin_message(client, data)
        finally:
            self.admin_clients.discard(client)
            client.close()

    async def process_admin_message(self, client: ClientSession, data: Dict[str, Any]):
        command = data.get("command")
        payload = data.get("payload", {})
        if command == "ping":
            await client.send({"type": "pong"})
        elif command == "get_state":
            await client.send({"type": "state", "state": self.engine.get_admin_state()})
        elif command == "set_name":
            self.engine.set_contestant_name(payload["seat"], payload["name"])
        elif command == "adjust_score":
            self.engine.adjust_score(payload["seat"], payload["delta"], payload.get("reason", "manual"))
        elif command == "load_default_questions":
            await self.load_default_questions()
        elif command == "add_question":
            await self.handle_add_question(client, payload)
        elif command == "khoi_dong_start_private":
            self.engine.start_khoi_dong_private()
        elif command == "khoi_dong_start_shared":
            self.engine.start_khoi_dong_shared()
        elif command == "khoi_dong_next_private":
            self.engine.next_private_question(payload["seat"])
        elif command == "khoi_dong_next_shared":
            self.engine.next_shared_question()
        elif command == "finalize_question":
            self.engine.finalize_current_question(timeout=payload.get("timeout", False))
        elif command == "obstacle_start":
            self.engine.start_obstacle()
        elif command == "obstacle_open_row":
            self.engine.open_row(payload["row"], payload["seat"])
        elif command == "obstacle_finalize_row":
            self.engine.finalize_obstacle_row(payload["row"], timeout=payload.get("timeout", False))
        elif command == "obstacle_keyword":
            self.engine.solve_obstacle(payload["seat"], payload["answer"])
        elif command == "obstacle_central":
            self.engine.answer_central()
        elif command == "tang_toc_start":
            self.engine.start_turbo()
        elif command == "tang_toc_next":
            self.engine.next_turbo_question()
        elif command == "ve_dich_start":
            self.engine.start_final()
        elif command == "ve_dich_next":
            self.engine.next_final_question()
        elif command == "ve_dich_finalize":
            self.engine.finalize_final_question(timeout=payload.get("timeout", False))
        elif command == "tiebreak_start":
            self.engine.start_tiebreak()
        elif command == "tiebreak_next":
            self.engine.next_tiebreak_question()
        else:
            await client.send({"type": "error", "message": f"Unknown command {command}"})

    # ------------------------------------------------------------------

    async def handle_add_question(self, client: ClientSession, payload: Dict[str, Any]):
        phase = payload.get("phase")
        try:
            if phase == "khoi_dong_private":
                seat = int(payload["seat"])
                question = Question.from_dict(payload["question"])
                self.engine.add_khoi_dong_private_question(seat, question)
            elif phase == "khoi_dong_shared":
                question = Question.from_dict(payload["question"])
                self.engine.add_khoi_dong_shared_question(question)
            elif phase == "obstacle_row":
                question = Question.from_dict(payload["question"])
                self.engine.add_obstacle_row(question)
            elif phase == "obstacle_central":
                question = Question.from_dict(payload["question"])
                self.engine.set_obstacle_central(question)
            elif phase == "obstacle_keyword":
                keyword = str(payload.get("keyword", ""))
                self.engine.set_obstacle_keyword(keyword)
            elif phase == "tang_toc":
                question = Question.from_dict(payload["question"])
                time_limit = float(payload.get("timeLimit", 10.0))
                self.engine.add_turbo_question(question, time_limit)
            elif phase == "ve_dich":
                question = Question.from_dict(payload["question"])
                value = int(payload.get("value", 20))
                owner = int(payload.get("owner", 1))
                star = bool(payload.get("star", False))
                self.engine.add_final_question(
                    FinalQuestion(question=question, value=value, owner=owner, star=star)
                )
            elif phase == "tiebreak":
                question = Question.from_dict(payload["question"])
                self.engine.add_tiebreak_question(question)
            else:
                raise ValueError(f"Unknown phase '{phase}'")
        except (KeyError, ValueError, TypeError) as exc:
            await client.send({"type": "error", "message": f"Không thể thêm câu hỏi: {exc}"})
            return
        await client.send({"type": "info", "message": "Đã thêm dữ liệu mới."})
        await client.send({"type": "state", "state": self.engine.get_admin_state()})

    async def handle_display(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        client = ClientSession(reader=reader, writer=writer, role="display")
        self.display_clients.add(client)
        await client.send({"type": "welcome", "role": "display"})
        await client.send({"type": "state", "state": self.engine.get_public_state()})
        try:
            while not reader.at_eof():
                raw = await reader.readline()
                if not raw:
                    break
        finally:
            self.display_clients.discard(client)
            client.close()

    async def handle_contestant(self, seat: int, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        client = ClientSession(reader=reader, writer=writer, role="contestant", seat=seat)
        self.contestant_clients[seat].add(client)
        await client.send({"type": "welcome", "role": "contestant", "seat": seat})
        await client.send({"type": "state", "state": self.engine.get_public_state()})
        try:
            while not reader.at_eof():
                raw = await reader.readline()
                if not raw:
                    break
                try:
                    data = json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError:
                    await client.send(
                        {
                            "type": "error",
                            "message": "Invalid contestant message received. Closing connection.",
                        }
                    )
                    break
                await self.process_contestant_message(client, data)
        finally:
            self.contestant_clients[seat].discard(client)
            client.close()

    async def process_contestant_message(self, client: ClientSession, data: Dict[str, Any]):
        action = data.get("action")
        seat = client.seat
        if action == "answer":
            answer = data.get("answer", "")
            if self.engine.phase == "tang_toc":
                self.engine.submit_turbo_answer(seat, answer)
            elif self.engine.phase == "ve_dich":
                self.engine.submit_final_answer(seat, answer)
            else:
                self.engine.submit_answer(seat, answer)
        elif action == "buzz":
            accepted = self.engine.register_buzz(seat)
            await client.send({"type": "buzz_ack", "accepted": accepted})
        elif action == "solve_obstacle":
            result = self.engine.solve_obstacle(seat, data.get("answer", ""))
            await client.send({"type": "obstacle_ack", "success": result})
        else:
            await client.send({"type": "error", "message": f"Unknown action {action}"})

    # ------------------------------------------------------------------

    async def load_default_questions(self):
        if not DATA_FILE.exists():
            raise FileNotFoundError(f"Không tìm thấy dữ liệu mẫu tại {DATA_FILE}")
        with DATA_FILE.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        for seat, entries in raw["khoi_dong"]["private"].items():
            questions = [Question.from_dict(item) for item in entries]
            self.engine.load_khoi_dong_private(int(seat), questions)
        shared = [Question.from_dict(item) for item in raw["khoi_dong"]["shared"]]
        self.engine.load_khoi_dong_shared(shared)
        obstacle_rows = [Question.from_dict(item) for item in raw["obstacle"]["rows"]]
        central = raw["obstacle"].get("central")
        central_q = Question.from_dict(central) if central else None
        self.engine.load_obstacle(raw["obstacle"]["keyword"], obstacle_rows, central_q)
        turbo_questions = [
            (Question.from_dict(item), float(item.get("time", 10))) for item in raw.get("tang_toc", [])
        ]
        self.engine.load_turbo(turbo_questions)
        final_questions = [
            FinalQuestion(
                question=Question.from_dict(item),
                value=int(item.get("value", 20)),
                owner=int(item.get("owner", 1)),
                star=bool(item.get("star", False)),
            )
            for item in raw.get("ve_dich", [])
        ]
        self.engine.load_final_questions(final_questions)
        tiebreak = [Question.from_dict(item) for item in raw.get("tiebreak", [])]
        self.engine.load_tiebreak(tiebreak)

    async def load_media_config(self):
        if MEDIA_FILE.exists():
            with MEDIA_FILE.open("r", encoding="utf-8") as f:
                config = json.load(f)
            self.engine.set_media_config(config)
        else:
            self.engine.set_media_config({})

    # ------------------------------------------------------------------

    async def start(self):
        await self.load_default_questions()
        await self.load_media_config()
        self.tick_task = self.loop.create_task(self.state_tick())
        admin_server = await asyncio.start_server(self.handle_admin, host="0.0.0.0", port=ADMIN_PORT)
        display_server = await asyncio.start_server(self.handle_display, host="0.0.0.0", port=DISPLAY_PORT)
        contestant_servers = [
            await asyncio.start_server(
                lambda r, w, seat=seat: self.handle_contestant(seat, r, w),
                host="0.0.0.0",
                port=port,
            )
            for seat, port in CONTESTANT_PORTS.items()
        ]
        print("Máy chủ sẵn sàng")
        try:
            await asyncio.gather(
                admin_server.serve_forever(),
                display_server.serve_forever(),
                *(server.serve_forever() for server in contestant_servers),
            )
        finally:
            admin_server.close()
            display_server.close()
            for server in contestant_servers:
                server.close()
            await admin_server.wait_closed()
            await display_server.wait_closed()
            for server in contestant_servers:
                await server.wait_closed()

    async def state_tick(self):
        while True:
            await asyncio.sleep(TICK_INTERVAL)
            await self.broadcast_state()


async def main():
    server = OlympusServer()
    await server.start()


if __name__ == "__main__":
    asyncio.run(main())
