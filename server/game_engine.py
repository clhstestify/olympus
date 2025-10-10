from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .models import Contestant, Question, TimerHandle, normalize_answer, timestamp


@dataclass
class KhoiDongState:
    mode: str = "private"  # or "shared"
    private_progress: Dict[int, int] = field(default_factory=lambda: {1: 0, 2: 0, 3: 0, 4: 0})
    shared_index: int = 0
    private_questions: Dict[int, List[Question]] = field(default_factory=lambda: {1: [], 2: [], 3: [], 4: []})
    shared_questions: List[Question] = field(default_factory=list)
    answered_shared: Dict[str, List[int]] = field(default_factory=dict)


@dataclass
class ObstacleRow:
    question: Question
    revealed: bool = False
    attempted_by: List[int] = field(default_factory=list)
    winner: Optional[int] = None


@dataclass
class ObstacleState:
    rows: List[ObstacleRow] = field(default_factory=list)
    keyword: str = ""
    central_question: Optional[Question] = None
    revealed_central: bool = False
    solved_by: Optional[int] = None
    eliminations: Dict[int, bool] = field(default_factory=lambda: {1: False, 2: False, 3: False, 4: False})
    revealed_count: int = 0
    central_available: bool = False


@dataclass
class TurboQuestion:
    question: Question
    time_limit: float
    answers: Dict[int, Tuple[Optional[str], Optional[float]]] = field(default_factory=dict)


@dataclass
class TurboState:
    index: int = 0
    questions: List[TurboQuestion] = field(default_factory=list)


@dataclass
class FinalQuestion:
    question: Question
    value: int
    owner: int
    star: bool = False
    steal_window: float = 5.0
    stolen_by: Optional[int] = None


@dataclass
class FinalState:
    queue: List[FinalQuestion] = field(default_factory=list)
    active_index: int = -1
    awaiting_owner: Optional[int] = None
    steal_deadline: Optional[float] = None


@dataclass
class TiebreakState:
    questions: List[Question] = field(default_factory=list)
    index: int = 0


class GameEngine:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.contestants: Dict[int, Contestant] = {i: Contestant(seat=i, name=f"Thí sinh {i}") for i in range(1, 5)}
        self.phase: str = "idle"
        self.subphase: Optional[str] = None
        self.khoi_dong = KhoiDongState()
        self.obstacle = ObstacleState()
        self.turbo = TurboState()
        self.final = FinalState()
        self.tiebreak = TiebreakState()
        self.current_question: Optional[Question] = None
        self.question_owner: Optional[int] = None
        self.current_timer: Optional[TimerHandle] = None
        self.question_deadline: Optional[float] = None
        self.buzz_winner: Optional[int] = None
        self.buzz_blocked: Dict[int, bool] = {i: False for i in range(1, 5)}
        self.buzz_history: List[Dict[str, Any]] = []
        self.log: List[Dict[str, Any]] = []
        self.state_listeners: List[Any] = []
        self.media_config: Dict[str, Any] = {}

    # Utility -----------------------------------------------------------------

    def _cancel_timer(self):
        if self.current_timer:
            self.current_timer.cancel()
            self.current_timer = None
            self.question_deadline = None

    def set_phase(self, phase: str, subphase: Optional[str] = None):
        self.phase = phase
        self.subphase = subphase
        self.current_question = None
        self.question_owner = None
        self.buzz_winner = None
        self._cancel_timer()
        self._emit(
            {
                "type": "phase",
                "phase": phase,
                "subphase": subphase,
                "media": self.get_media_info(),
            }
        )

    def set_listener(self, listener):
        self.state_listeners.append(listener)

    def _emit(self, payload: Dict[str, Any]):
        self.log.append({"ts": timestamp(), "payload": payload})
        for listener in list(self.state_listeners):
            listener(payload)

    def get_public_state(self) -> Dict[str, Any]:
        return {
            "phase": self.phase,
            "subphase": self.subphase,
            "contestants": [c.to_public() for c in self.contestants.values()],
            "currentQuestion": self.current_question.to_public() if self.current_question else None,
            "questionOwner": self.question_owner,
            "questionDeadline": self.question_deadline,
            "buzzWinner": self.buzz_winner,
            "media": self.get_media_info(),
            "khoiDong": {
                "mode": self.khoi_dong.mode,
                "privateProgress": self.khoi_dong.private_progress,
                "sharedIndex": self.khoi_dong.shared_index,
                "revealedShared": self.khoi_dong.answered_shared,
            },
            "obstacle": {
                "rows": [
                    {
                        "id": row.question.id,
                        "prompt": row.question.prompt,
                        "revealed": row.revealed,
                        "winner": row.winner,
                    }
                    for row in self.obstacle.rows
                ],
                "revealedCount": self.obstacle.revealed_count,
                "centralAvailable": self.obstacle.central_available,
                "solvedBy": self.obstacle.solved_by,
            },
            "turbo": {
                "index": self.turbo.index,
                "total": len(self.turbo.questions),
            },
            "final": {
                "activeIndex": self.final.active_index,
                "awaitingOwner": self.final.awaiting_owner,
                "stealDeadline": self.final.steal_deadline,
            },
        }

    def get_admin_state(self) -> Dict[str, Any]:
        data = self.get_public_state()
        data.update(
            {
                "contestants": [c.to_admin() for c in self.contestants.values()],
                "khoiDongQuestions": {
                    seat: [q.to_public() for q in questions]
                    for seat, questions in self.khoi_dong.private_questions.items()
                },
                "khoiDongShared": [q.to_public() for q in self.khoi_dong.shared_questions],
                "obstacle": {
                    **data["obstacle"],
                    "keyword": self.obstacle.keyword,
                    "centralQuestion": self.obstacle.central_question.to_public()
                    if self.obstacle.central_question
                    else None,
                },
                "turboQuestions": [
                    {"id": tq.question.id, "prompt": tq.question.prompt, "timeLimit": tq.time_limit}
                    for tq in self.turbo.questions
                ],
                "finalQueue": [
                    {
                        "question": fq.question.to_public(),
                        "value": fq.value,
                        "owner": fq.owner,
                        "star": fq.star,
                        "stolenBy": fq.stolen_by,
                    }
                    for fq in self.final.queue
                ],
                "tiebreak": {
                    "index": self.tiebreak.index,
                    "remaining": len(self.tiebreak.questions) - self.tiebreak.index,
                },
            }
        )
        return data

    # Media ------------------------------------------------------------------

    def set_media_config(self, config: Dict[str, Any]):
        self.media_config = config or {}

    def get_media_info(self) -> Dict[str, Any]:
        if not self.media_config:
            return {}
        media = self.media_config.get(self.phase, {})
        if not isinstance(media, dict):
            return {}
        result = dict(media.get("default", {}))
        if self.subphase:
            sub_data = media.get("subphases", {}).get(self.subphase)
            if isinstance(sub_data, dict):
                result.update(sub_data)
            else:
                sub_direct = media.get(self.subphase)
                if isinstance(sub_direct, dict):
                    result.update(sub_direct)
        else:
            direct_default = {k: v for k, v in media.items() if k not in {"default", "subphases"}}
            result.update(direct_default)
        return result

    def reset_answers(self):
        for contestant in self.contestants.values():
            contestant.last_answer = None
            contestant.last_answer_time = None

    # Contestant management ---------------------------------------------------

    def set_contestant_name(self, seat: int, name: str):
        self.contestants[seat].name = name
        self._emit({"type": "contestant:update", "seat": seat, "name": name})

    def adjust_score(self, seat: int, delta: int, reason: str = "manual"):
        contestant = self.contestants[seat]
        contestant.score += delta
        self._emit(
            {
                "type": "score",
                "seat": seat,
                "delta": delta,
                "reason": reason,
                "score": contestant.score,
            }
        )

    # Timer management --------------------------------------------------------

    def _start_timer(self, duration: float, callback):
        self._cancel_timer()
        self.question_deadline = timestamp() + duration
        self.current_timer = TimerHandle(self.loop, duration, callback)

    # Khởi động ---------------------------------------------------------------

    def load_khoi_dong_private(self, seat: int, questions: List[Question]):
        self.khoi_dong.private_questions[seat] = questions
        self.khoi_dong.private_progress[seat] = 0
        self._emit({"type": "khoi_dong:load_private", "seat": seat, "count": len(questions)})

    def load_khoi_dong_shared(self, questions: List[Question]):
        self.khoi_dong.shared_questions = questions
        self.khoi_dong.shared_index = 0
        self.khoi_dong.answered_shared = {}
        self._emit({"type": "khoi_dong:load_shared", "count": len(questions)})

    def add_khoi_dong_private_question(self, seat: int, question: Question):
        bucket = self.khoi_dong.private_questions.setdefault(seat, [])
        bucket.append(question)
        self._emit(
            {
                "type": "khoi_dong:add_private",
                "seat": seat,
                "question": question.to_public(),
                "count": len(bucket),
            }
        )

    def add_khoi_dong_shared_question(self, question: Question):
        self.khoi_dong.shared_questions.append(question)
        self._emit(
            {
                "type": "khoi_dong:add_shared",
                "index": len(self.khoi_dong.shared_questions) - 1,
                "question": question.to_public(),
                "count": len(self.khoi_dong.shared_questions),
            }
        )

    def start_khoi_dong_private(self):
        self.set_phase("khoi_dong", "private")

    def start_khoi_dong_shared(self):
        self.set_phase("khoi_dong", "shared")

    def next_private_question(self, seat: int):
        if self.phase != "khoi_dong" or self.subphase != "private":
            raise RuntimeError("Not in private round")
        idx = self.khoi_dong.private_progress.get(seat, 0)
        questions = self.khoi_dong.private_questions.get(seat) or []
        if idx >= len(questions):
            self._emit({"type": "khoi_dong:done_private", "seat": seat})
            self.current_question = None
            self.question_owner = None
            self._cancel_timer()
            return None
        self.reset_answers()
        question = questions[idx]
        self.khoi_dong.private_progress[seat] = idx + 1
        self.current_question = question
        self.question_owner = seat
        self.buzz_winner = seat
        self._emit(
            {
                "type": "question:start",
                "phase": "khoi_dong_private",
                "seat": seat,
                "question": question.to_public(),
            }
        )
        self._start_timer(3.0, lambda: self.finalize_current_question(timeout=True))
        return question

    def next_shared_question(self):
        if self.phase != "khoi_dong" or self.subphase != "shared":
            raise RuntimeError("Not in shared round")
        if self.khoi_dong.shared_index >= len(self.khoi_dong.shared_questions):
            self.current_question = None
            self._emit({"type": "khoi_dong:done_shared"})
            return None
        self.reset_answers()
        question = self.khoi_dong.shared_questions[self.khoi_dong.shared_index]
        self.khoi_dong.shared_index += 1
        self.current_question = question
        self.question_owner = None
        self.buzz_winner = None
        self.buzz_blocked = {i: False for i in range(1, 5)}
        self._emit(
            {
                "type": "question:start",
                "phase": "khoi_dong_shared",
                "question": question.to_public(),
                "index": self.khoi_dong.shared_index,
            }
        )
        self._start_timer(3.0, lambda: self.skip_shared_question())
        return question

    def skip_shared_question(self):
        if self.phase != "khoi_dong" or self.subphase != "shared":
            return
        if not self.current_question:
            return
        self._emit({"type": "khoi_dong:skip"})
        self.current_question = None
        self.question_owner = None
        self.buzz_winner = None
        self._cancel_timer()

    def register_buzz(self, seat: int):
        if self.phase == "khoi_dong" and self.subphase == "shared":
            if self.obstacle.eliminations.get(seat):
                return False
            if self.buzz_blocked.get(seat):
                return False
            if not self.current_question:
                return False
            if self.buzz_winner is not None:
                return False
            self.buzz_winner = seat
            self.question_owner = seat
            self._start_timer(3.0, lambda: self.finalize_current_question(timeout=True))
            self._emit({"type": "buzz", "seat": seat})
            return True
        if self.phase == "cau_hoi_phu":
            if not self.current_question or self.buzz_winner is not None:
                return False
            self.buzz_winner = seat
            self.question_owner = seat
            self._start_timer(3.0, lambda: self.finalize_tiebreak(timeout=True))
            self._emit({"type": "tiebreak:buzz", "seat": seat})
            return True
        if self.obstacle.eliminations.get(seat):
            return False
        return False

    # Answer management -------------------------------------------------------

    def submit_answer(self, seat: int, answer: str):
        contestant = self.contestants[seat]
        contestant.last_answer = answer
        contestant.last_answer_time = timestamp()
        self._emit({"type": "answer", "seat": seat, "answer": answer})

    def finalize_current_question(self, timeout: bool = False):
        if not self.current_question:
            return None
        question = self.current_question
        owner = self.question_owner
        self._cancel_timer()
        result: Dict[str, Any] = {
            "questionId": question.id,
            "phase": self.phase,
            "subphase": self.subphase,
            "owner": owner,
            "timeout": timeout,
        }
        answer = None
        if owner:
            answer = self.contestants[owner].last_answer
            result["answer"] = answer
            correct = answer is not None and normalize_answer(answer) == normalize_answer(question.answer)
            result["correct"] = correct
            if self.phase == "khoi_dong" and self.subphase == "private":
                if correct:
                    self.adjust_score(owner, 10, reason="khoi_dong_private")
            elif self.phase == "khoi_dong" and self.subphase == "shared":
                if self.buzz_winner is None:
                    # question skipped
                    pass
                else:
                    if correct:
                        self.adjust_score(owner, 10, reason="khoi_dong_shared")
                        self.khoi_dong.answered_shared.setdefault(question.id, []).append(owner)
                        self.current_question = None
                    else:
                        self.adjust_score(owner, -5, reason="khoi_dong_shared_wrong")
                        self.buzz_blocked[owner] = True
                        self.buzz_winner = None
                        self.question_owner = None
                        self.current_question = question
                        self._start_timer(3.0, lambda: self.skip_shared_question())
                        self._emit({"type": "question:continue"})
                        return result
        else:
            result["answer"] = None
            result["correct"] = False
        self.current_question = None
        self.question_owner = None
        self.buzz_winner = None
        self._emit({"type": "question:final", "result": result, "correctAnswer": question.answer})
        return result

    # Obstacle ---------------------------------------------------------------

    def load_obstacle(self, keyword: str, rows: List[Question], central: Optional[Question]):
        self.obstacle = ObstacleState(
            rows=[ObstacleRow(question=q) for q in rows],
            keyword=keyword,
            central_question=central,
        )
        self._emit({"type": "obstacle:load", "rows": len(rows), "keywordLength": len(keyword)})

    def add_obstacle_row(self, question: Question):
        self.obstacle.rows.append(ObstacleRow(question=question))
        self._emit(
            {
                "type": "obstacle:add_row",
                "row": len(self.obstacle.rows) - 1,
                "question": question.to_public(),
                "count": len(self.obstacle.rows),
            }
        )

    def set_obstacle_central(self, question: Question):
        self.obstacle.central_question = question
        self.obstacle.revealed_central = False
        self.obstacle.central_available = False
        self._emit({"type": "obstacle:set_central", "question": question.to_public()})

    def set_obstacle_keyword(self, keyword: str):
        self.obstacle.keyword = keyword
        self._emit({"type": "obstacle:set_keyword", "keyword": keyword, "length": len(keyword)})

    def start_obstacle(self):
        self.set_phase("vuot_chuong_ngai_vat")
        self.obstacle.revealed_count = 0

    def open_row(self, index: int, seat: int):
        if self.phase != "vuot_chuong_ngai_vat":
            raise RuntimeError("Not in obstacle phase")
        if index < 0 or index >= len(self.obstacle.rows):
            raise IndexError("Invalid row index")
        row = self.obstacle.rows[index]
        row.attempted_by.append(seat)
        self.reset_answers()
        self.current_question = row.question
        self.question_owner = seat
        self.buzz_winner = seat
        self._start_timer(15.0, lambda: self.finalize_obstacle_row(index, timeout=True))
        self._emit(
            {
                "type": "obstacle:row_start",
                "row": index,
                "seat": seat,
                "question": row.question.to_public(),
            }
        )

    def finalize_obstacle_row(self, index: int, timeout: bool = False):
        row = self.obstacle.rows[index]
        owner = self.question_owner
        self._cancel_timer()
        if row.revealed:
            self.current_question = None
            self.question_owner = None
            self.buzz_winner = None
            return
        answer = self.contestants[owner].last_answer if owner else None
        correct = answer is not None and normalize_answer(answer) == normalize_answer(row.question.answer)
        if correct:
            row.revealed = True
            row.winner = owner
            self.obstacle.revealed_count += 1
            self.adjust_score(owner, 10, reason="obstacle_row")
        self._emit(
            {
                "type": "obstacle:row_final",
                "row": index,
                "seat": owner,
                "answer": answer,
                "correct": correct,
                "correctAnswer": row.question.answer,
                "timeout": timeout,
            }
        )
        self.current_question = None
        self.question_owner = None
        self.buzz_winner = None
        if self.obstacle.revealed_count == len(self.obstacle.rows):
            self.obstacle.central_available = True

    def solve_obstacle(self, seat: int, answer: str):
        if self.phase != "vuot_chuong_ngai_vat":
            return False
        if self.obstacle.solved_by is not None:
            return False
        if self.obstacle.eliminations.get(seat):
            return False
        normalized = normalize_answer(answer)
        keyword = normalize_answer(self.obstacle.keyword)
        if normalized == keyword:
            stage = self.obstacle.revealed_count
            points_map = {0: 60, 1: 50, 2: 40, 3: 30, 4: 20}
            points = points_map.get(stage, 20)
            self.adjust_score(seat, points, reason="obstacle_keyword")
            self.obstacle.solved_by = seat
            self._emit(
                {
                    "type": "obstacle:solved",
                    "seat": seat,
                    "answer": answer,
                    "points": points,
                }
            )
            return True
        self.obstacle.eliminations[seat] = True
        self._emit({"type": "obstacle:wrong_keyword", "seat": seat, "answer": answer})
        return False

    def answer_central(self):
        if not self.obstacle.central_question:
            raise RuntimeError("No central question")
        self.current_question = self.obstacle.central_question
        self.reset_answers()
        self.question_owner = None
        self.buzz_winner = None
        self._start_timer(15.0, lambda: self.finalize_central(timeout=True))
        self._emit(
            {
                "type": "obstacle:central_start",
                "question": self.obstacle.central_question.to_public(),
            }
        )

    def finalize_central(self, timeout: bool = False):
        self._cancel_timer()
        # central handled by owner answers when they buzz to solve afterwards
        self._emit({"type": "obstacle:central_final", "timeout": timeout})

    # Turbo -------------------------------------------------------------------

    def load_turbo(self, questions: List[Tuple[Question, float]]):
        self.turbo.questions = [TurboQuestion(question=q, time_limit=t) for q, t in questions]
        self.turbo.index = 0
        self._emit({"type": "turbo:load", "count": len(questions)})

    def add_turbo_question(self, question: Question, time_limit: float):
        self.turbo.questions.append(TurboQuestion(question=question, time_limit=time_limit))
        self._emit(
            {
                "type": "turbo:add",
                "index": len(self.turbo.questions) - 1,
                "question": question.to_public(),
                "timeLimit": time_limit,
                "count": len(self.turbo.questions),
            }
        )

    def start_turbo(self):
        self.set_phase("tang_toc")
        self.turbo.index = 0

    def next_turbo_question(self):
        if self.phase != "tang_toc":
            raise RuntimeError("Not in turbo phase")
        if self.turbo.index >= len(self.turbo.questions):
            self.current_question = None
            self._emit({"type": "turbo:done"})
            return None
        tq = self.turbo.questions[self.turbo.index]
        self.turbo.index += 1
        tq.answers = {seat: (None, None) for seat in self.contestants}
        self.reset_answers()
        self.current_question = tq.question
        self.question_owner = None
        self._start_timer(tq.time_limit, lambda: self.finalize_turbo_question())
        self._emit(
            {
                "type": "turbo:start",
                "question": tq.question.to_public(),
                "index": self.turbo.index,
                "timeLimit": tq.time_limit,
            }
        )
        return tq

    def submit_turbo_answer(self, seat: int, answer: str):
        if self.phase != "tang_toc" or not self.current_question:
            return
        tq = self.turbo.questions[self.turbo.index - 1]
        elapsed = timestamp() - (self.question_deadline - tq.time_limit)
        tq.answers[seat] = (answer, elapsed)
        self._emit({"type": "turbo:answer", "seat": seat, "answer": answer, "elapsed": elapsed})

    def finalize_turbo_question(self):
        tq = self.turbo.questions[self.turbo.index - 1]
        self._cancel_timer()
        correct_entries: List[Tuple[float, int]] = []
        for seat, (answer, elapsed) in tq.answers.items():
            if answer is None:
                continue
            if normalize_answer(answer) == normalize_answer(tq.question.answer):
                correct_entries.append((elapsed or 9999.0, seat))
        correct_entries.sort()
        award = [40, 30, 20, 10]
        placement_index = 0
        i = 0
        while i < len(correct_entries) and placement_index < len(award):
            same_time = [correct_entries[i]]
            j = i + 1
            while j < len(correct_entries) and abs(correct_entries[j][0] - correct_entries[i][0]) < 1e-3:
                same_time.append(correct_entries[j])
                j += 1
            points = award[placement_index]
            for _, seat in same_time:
                self.adjust_score(seat, points, reason="tang_toc")
            placement_index += len(same_time)
            i = j
        self.current_question = None
        self._emit(
            {
                "type": "turbo:final",
                "answers": {
                    seat: {
                        "answer": ans,
                        "elapsed": elapsed,
                        "correct": ans is not None and normalize_answer(ans) == normalize_answer(tq.question.answer),
                    }
                    for seat, (ans, elapsed) in tq.answers.items()
                },
                "correctAnswer": tq.question.answer,
            }
        )

    # Final -------------------------------------------------------------------

    def load_final_questions(self, queue: List[FinalQuestion]):
        self.final.queue = queue
        self.final.active_index = -1
        self.final.awaiting_owner = None
        self.final.steal_deadline = None
        self._emit({"type": "final:load", "count": len(queue)})

    def add_final_question(self, question: FinalQuestion):
        self.final.queue.append(question)
        self._emit(
            {
                "type": "final:add",
                "index": len(self.final.queue) - 1,
                "question": question.question.to_public(),
                "value": question.value,
                "owner": question.owner,
                "star": question.star,
                "count": len(self.final.queue),
            }
        )

    def start_final(self):
        self.set_phase("ve_dich")
        self.final.active_index = -1

    def next_final_question(self):
        if self.phase != "ve_dich":
            raise RuntimeError("Not in final phase")
        self.final.active_index += 1
        if self.final.active_index >= len(self.final.queue):
            self.current_question = None
            self._emit({"type": "final:done"})
            return None
        fq = self.final.queue[self.final.active_index]
        self.reset_answers()
        self.current_question = fq.question
        self.question_owner = fq.owner
        self.buzz_winner = fq.owner
        base_time = 15.0 if fq.value == 20 else 20.0
        self._start_timer(base_time, lambda: self.finalize_final_question(timeout=True))
        self._emit(
            {
                "type": "final:start",
                "question": fq.question.to_public(),
                "value": fq.value,
                "owner": fq.owner,
                "star": fq.star,
                "timeLimit": base_time,
            }
        )
        return fq

    def submit_final_answer(self, seat: int, answer: str):
        if self.phase != "ve_dich" or not self.current_question:
            return
        fq = self.final.queue[self.final.active_index]
        if seat == fq.owner:
            self.submit_answer(seat, answer)
        elif self.final.steal_deadline and timestamp() <= self.final.steal_deadline:
            self.contestants[seat].last_answer = answer
            self.contestants[seat].last_answer_time = timestamp()
            self._emit({"type": "final:steal_answer", "seat": seat, "answer": answer})

    def finalize_final_question(self, timeout: bool = False):
        fq = self.final.queue[self.final.active_index]
        owner = fq.owner
        owner_answer = self.contestants[owner].last_answer
        correct = owner_answer is not None and normalize_answer(owner_answer) == normalize_answer(fq.question.answer)
        value = fq.value * (2 if fq.star else 1)
        if correct:
            self.adjust_score(owner, value, reason="ve_dich")
            self._emit(
                {
                    "type": "final:owner_correct",
                    "seat": owner,
                    "value": value,
                    "answer": owner_answer,
                }
            )
            self.current_question = None
            return
        # owner wrong
        self.adjust_score(owner, -fq.value, reason="ve_dich_wrong")
        self._emit(
            {
                "type": "final:owner_wrong",
                "seat": owner,
                "value": fq.value,
                "answer": owner_answer,
                "correctAnswer": fq.question.answer,
            }
        )
        self.current_question = None
        self.final.awaiting_owner = owner
        self.final.steal_deadline = timestamp() + fq.steal_window
        self._emit(
            {
                "type": "final:steal_open",
                "owner": owner,
                "deadline": self.final.steal_deadline,
                "value": fq.value,
            }
        )
        self._start_timer(fq.steal_window, lambda: self.resolve_final_steal(fq))

    def resolve_final_steal(self, fq: FinalQuestion):
        self._cancel_timer()
        deadline = self.final.steal_deadline or timestamp()
        window_start = deadline - fq.steal_window
        best_seat = None
        best_time = None
        for seat, contestant in self.contestants.items():
            if seat == fq.owner:
                continue
            ans = contestant.last_answer
            ts = contestant.last_answer_time
            if ans is None or ts is None:
                continue
            if ts < window_start:
                continue
            if normalize_answer(ans) == normalize_answer(fq.question.answer):
                if best_time is None or ts < best_time:
                    best_time = ts
                    best_seat = seat
        if best_seat is not None:
            fq.stolen_by = best_seat
            self.adjust_score(best_seat, fq.value, reason="ve_dich_steal")
            self._emit(
                {
                    "type": "final:steal_success",
                    "seat": best_seat,
                    "value": fq.value,
                }
            )
        else:
            # find contestant who attempted but wrong
            for seat, contestant in self.contestants.items():
                if seat == fq.owner:
                    continue
                ans = contestant.last_answer
                ts = contestant.last_answer_time
                if ans is None or ts is None:
                    continue
                if normalize_answer(ans) != normalize_answer(fq.question.answer):
                    self.adjust_score(seat, -fq.value // 2, reason="ve_dich_steal_wrong")
                    self._emit(
                        {
                            "type": "final:steal_fail",
                            "seat": seat,
                            "value": fq.value // 2,
                            "answer": ans,
                        }
                    )
        self.final.awaiting_owner = None
        self.final.steal_deadline = None
        self._emit(
            {
                "type": "final:steal_result",
                "winner": best_seat,
                "correctAnswer": fq.question.answer,
            }
        )

    # Tie break ---------------------------------------------------------------

    def load_tiebreak(self, questions: List[Question]):
        self.tiebreak.questions = questions
        self.tiebreak.index = 0
        self._emit({"type": "tiebreak:load", "count": len(questions)})

    def add_tiebreak_question(self, question: Question):
        self.tiebreak.questions.append(question)
        self._emit(
            {
                "type": "tiebreak:add",
                "index": len(self.tiebreak.questions) - 1,
                "question": question.to_public(),
                "count": len(self.tiebreak.questions),
            }
        )

    def start_tiebreak(self):
        self.set_phase("cau_hoi_phu")
        self.tiebreak.index = 0

    def next_tiebreak_question(self):
        if self.phase != "cau_hoi_phu":
            raise RuntimeError("Not in tiebreak phase")
        if self.tiebreak.index >= len(self.tiebreak.questions):
            self.current_question = None
            self._emit({"type": "tiebreak:done"})
            return None
        question = self.tiebreak.questions[self.tiebreak.index]
        self.tiebreak.index += 1
        self.reset_answers()
        self.current_question = question
        self.buzz_winner = None
        self.question_owner = None
        self._start_timer(15.0, lambda: self.finalize_tiebreak(timeout=True))
        self._emit({"type": "tiebreak:start", "question": question.to_public()})
        return question

    def finalize_tiebreak(self, timeout: bool = False):
        self._cancel_timer()
        question = self.current_question
        seat = self.buzz_winner
        answer = None
        correct = False
        if seat and question:
            answer = self.contestants[seat].last_answer
            correct = answer is not None and normalize_answer(answer) == normalize_answer(question.answer)
        self._emit(
            {
                "type": "tiebreak:final",
                "timeout": timeout,
                "seat": seat,
                "answer": answer,
                "correct": correct,
                "correctAnswer": question.answer if question else None,
            }
        )
        self.current_question = None
        self.question_owner = None
        self.buzz_winner = None


__all__ = ["GameEngine", "FinalQuestion"]
